"""Estimate missing ink and its location with a shared local encoder.

Start with the location-only model trained on exactly the same folds. A
dense decoder must explain the change in coverage. Matched intact controls
and the hardest incorrect tiles compete with the score at the actual edit.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from fault_net import Locator, labels
from metrics import save_json
from omission_data import FOLDS, indices, open_data
from omission_net import RATE, evidence, file, operating_points, trained
from phase import record
from prepare import digest
from torch import nn
from torch.nn import functional as F

SEED = 36711
SHIFTS = (0, 1, -1, 2, -2, 3, -3)
BS = 24
EPOCHS = 10


class InkNet(nn.Module):
    def __init__(self, locator):
        super().__init__()
        if not locator.guided:
            raise ValueError("missing reference encoder")
        self.encoder = locator.body
        self.expand = nn.Sequential(nn.Conv2d(32, 48, 3, padding=1), nn.PixelShuffle(2))
        self.decode = nn.Sequential(
            nn.Conv2d(12 + 32 + 48, 48, 1),
            nn.SiLU(),
            nn.Conv2d(48, 32, 3, padding=1),
            nn.SiLU(),
            nn.Conv2d(32, 16, 1),
            nn.PixelShuffle(4),
        )
        self.refine = nn.Conv2d(32, 2, 1)
        nn.init.zeros_(self.refine.weight)
        nn.init.zeros_(self.refine.bias)

    def forward(self, x):
        if x.shape[1:] != (3, 128, 128):
            raise ValueError("expected candidate, reference and registered reference")
        actual = x[:, 0:1]
        planes = torch.cat([x - 0.5, x[:, 1:] - actual], 1)
        folded = F.pixel_unshuffle(planes, 2).contiguous(
            memory_format=torch.channels_last
        )
        a = self.encoder[0](folded)
        b = self.encoder[2](self.encoder[1](a))
        state = b
        for i in range(3, 7):
            state = self.encoder[i](state)
        heat = 0.36 * self.encoder[7](state) + self.refine(state)
        head = self.expand(state)
        skip = F.pixel_unshuffle(x - 0.5, 4)
        detail = self.decode(torch.cat([head, b, skip], 1))
        # No output can darken a saturated cell or lighten the submitted stroke.
        ink = detail + 2 * (x[:, 1:2] + x[:, 2:3] - 1) - 4.0
        return heat, ink[:, 0]


def training_batch(data, masks, pairs, dy, dx):
    var, idx = pairs.T
    n = len(idx)
    r = n // 2
    both = np.r_[idx, idx[:r]]
    label = data["edited"][both]
    x = np.stack([label, data["ref"][both], data["warped"][both]], 1)
    x[:n, 0] = masks["changed"][var, idx]
    x[:n, 2] = masks["aligned"][var, idx]
    if dx or dy:
        x = move(x, dy, dx)
        label = move(label, dy, dx)
    local = labels(label, x[:, 0])
    wt = torch.from_numpy(local).float()
    y = torch.from_numpy(label).float() / 255
    return torch.from_numpy(x).float() / 255, y, wt


def move(raw, dy, dx):
    if not (-8 < dy < 8 and -8 < dx < 8):
        raise ValueError("out-of-range training offset")
    q = np.roll(raw, (dy, dx), axis=(-2, -1))
    if dy:
        q[..., slice(0, dy) if dy > 0 else slice(dy, None), :] = 0
    if dx:
        q[..., slice(0, dx) if dx > 0 else slice(dx, None)] = 0
    return q


def objective(images, target, amount, n, heat, ink):
    # Only the observable residual is approximated. Coverages cannot sum above 1.
    raw = images[:, 0]
    headroom = 1 - raw
    add = F.relu(target - raw)
    probability = (add / headroom.clamp_min(1e-4)).clamp(0, 1)
    mass = ink.sigmoid() * headroom
    entropy = F.binary_cross_entropy_with_logits(ink, probability, reduction="none")
    weight = torch.where(add > 0.15, 1.4, 1.0)
    dense = (headroom * weight * entropy + 2 * (mass - add).square()).sum() / max(
        1, n * 140
    )
    active = amount > 0
    truth = active.float()
    focal = F.binary_cross_entropy_with_logits(heat, truth, reduction="none")
    p = heat.sigmoid()
    # Local credit is shared across all correct tiles. Background tiles are
    # supervised even for real cases with an apparently imperfect reference.
    local = (focal * (p - truth).abs() * (1 + 0.7 * amount.sqrt())).sum() / max(
        1, n * 10
    )
    logits = heat[:n].flatten(1)
    keep = active[:n].flatten(1)
    positives = logits.masked_fill(~keep, -100).logsumexp(1)
    false = logits.masked_fill(keep, -100).logsumexp(1)
    empty = heat[n:].flatten(1).logsumexp(1)
    ranking = F.softplus(false - positives + 1).mean()
    hardest = F.softplus(empty[None, :] - positives[:, None] + 2).mean()
    contrast = F.softplus(-positives + 2).mean() + F.softplus(empty - 1).mean()
    return (
        0.38 * dense + 0.5 * local + 0.25 * ranking + 0.35 * hardest + 0.16 * contrast
    )


@torch.inference_mode()
def infer(net, inputs):
    heat = []
    masks = []
    for i in range(0, len(inputs[0]), 32):
        batch = (
            torch.from_numpy(np.stack([x[i : i + 32] for x in inputs], 1)).float() / 255
        )
        score, ink = net(batch)
        added = (1.0 - batch[:, 0]) * torch.sigmoid(ink)
        pred = torch.round(255.0 * (batch[:, 0] + added)).clamp(0, 255).byte()
        heat.append(score.numpy())
        masks.append(pred.numpy())
    scores = np.concatenate(heat)
    tiles = np.concatenate(masks)
    if not np.isfinite(scores).all() or (tiles < inputs[0]).any():
        raise ValueError("invalid suggested ink")
    return scores, tiles


def params(root, fold):
    return root / f"ink/loc-{fold}.npz"


def load(root, fold):
    path = params(root, fold)
    meta = read(path.with_suffix(".json"))
    if (
        meta["model"] != digest(path)
        or meta["parent"] != digest(file(root, "paired", fold))
        or meta["fold"] != fold
        or meta["source"] != digest(root / "omission/data.json")
    ):
        raise ValueError("changed ink model")
    net = InkNet(Locator("paired"))
    with np.load(path, allow_pickle=False) as weights:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in weights.items()})
    return net.to(memory_format=torch.channels_last).eval(), meta


def measure(net, current, changed, visible):
    from infill_study import improvement, propose

    output, pred = infer(net, current)
    observed, added = infer(net, changed)
    clear = current[0]
    errors = labels(clear, changed[0])
    marks = operating_points(output, observed[visible], errors[visible])
    photos = np.concatenate([clear, changed[0]])
    proposal = np.concatenate([pred, added])
    candidates = []
    for cutoff in (24, 64, 112):
        base, corr = np.split(propose(photos, proposal, cutoff, 1.0), 2)
        quality = improvement(
            clear[visible], changed[0][visible], corr[visible], base[visible]
        )
        candidates.append({"level": cutoff, **quality})
    best = max(candidates, key=lambda z: z["gain"])
    marks["proposal"] = best
    marks["score"] = (
        marks["grade"]
        + 0.40 * marks["rates"][str(RATE)]["correct"] / visible.sum()
        + 0.45 * best["gain"]
    )
    marks["score"] = float(marks["score"])
    return marks


def train(root, fold, epochs=EPOCHS, threads=1):
    path = params(root, fold)
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    started = monotonic()
    torch.set_num_threads(threads)
    torch.manual_seed(SEED + fold)
    rng = np.random.default_rng(SEED + fold)
    _, data, masks, doc = open_data(root)
    train_set, val, test = indices(doc, fold)
    orig, alternate = evidence(data, masks, val)
    visible = np.asarray(doc["eligible"][0])[val]
    old = trained(root, "paired", fold)[0]
    net = InkNet(old).to(memory_format=torch.channels_last)
    encoder = list(net.encoder.parameters())
    heads = [p for k, p in net.named_parameters() if not k.startswith("encoder.")]
    opt = torch.optim.AdamW(
        [{"params": encoder, "lr": 0.00048}, {"params": heads, "lr": 0.0016}],
        weight_decay=0.01,
    )
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00005)
    best = -np.inf
    history = []
    for epoch in range(1, epochs + 1):
        net.train()
        running = []
        for i, ids in enumerate(
            np.array_split(rng.permutation(train_set), len(train_set) // BS)
        ):
            dy, dx = rng.choice(SHIFTS, 2).tolist() if i % 3 else (0, 0)
            x, y, amt = training_batch(data, masks, ids, dy, dx)
            opt.zero_grad(set_to_none=True)
            heat, ink = net(x)
            loss = objective(x, y, amt, len(ids), heat, ink)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 2.0, error_if_nonfinite=True
            )
            opt.step()
            running.append(float(loss.detach()))
            if epoch == 1 and i in (0, 30, 200):
                print(
                    "step",
                    fold,
                    i,
                    round(monotonic() - started, 2),
                    running[-1],
                    flush=True,
                )
        sched.step()
        info = measure(net.eval(), orig, alternate, visible)
        history.append(
            {
                "epoch": epoch,
                "train": float(np.mean(running)),
                "seconds": round(monotonic() - started, 2),
                **info,
            }
        )
        if info["score"] > best:
            best = info["score"]
            selected = epoch
            record(path, net)
        print(
            "ink",
            fold,
            epoch,
            history[-1]["seconds"],
            round(info["score"], 4),
            info["rates"][str(RATE)]["correct"],
            info["located"],
            info["proposal"],
            flush=True,
        )
    save_json(
        path.with_suffix(".json"),
        {
            "source": digest(root / "omission/data.json"),
            "model": digest(path),
            "parent": digest(file(root, "paired", fold)),
            "fold": fold,
            "history": history,
            "chosen": selected,
            "training": len(train_set),
            "validation": len(val),
            "test": len(test),
            "seed": SEED + fold,
            "torch": str(torch.__version__),
            "threads": threads,
        },
    )
    check = measure(load(root, fold)[0], orig, alternate, visible)
    if check["score"] != best:
        raise ValueError("ink calibration replay changed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument(
        "--folds", nargs="+", type=int, choices=range(FOLDS), default=range(FOLDS)
    )
    ap.add_argument("--epochs", type=int, default=EPOCHS)
    ap.add_argument("--threads", type=int, default=1)
    a = ap.parse_args()
    for k in a.folds:
        train(a.root, k, a.epochs, a.threads)
