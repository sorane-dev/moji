"""Calibrate the full one-image ensemble on untouched training radicals.

This model sees the coverage predictions and the spread across compiled
outline candidates. Neither supplied measurements nor glyph names are
features. Reserve the last quarter of calibration training glyphs for the
separate task of predicting whether a whole glyph needs another observation.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from confidence_data import GROUPS
from critical import RING, sensitive, windows
from grid_features import encode
from grid_net import predict as grid_predict
from grid_sensors import Grid
from metrics import save_json
from phase import record
from pixel_stack import OPTIONS, stacked
from prepare import digest, split
from qa_data import candidates
from torch import nn
from torch.nn import functional as F
from voting import LEVELS, binarize

POINTS = 6144
BATCH = 64
SEEDS = (157821, 157823, 157831)


def contract(root):
    return {
        "source": digest(root / "grid/sensors.json"),
        "sizes": list(LEVELS),
        "samples": POINTS,
        "training": digest(root / "qa/cal_train/manifest.json"),
        "validation": digest(root / "qa/cal_validation/manifest.json"),
    }


def patches(root, grid, raw, tiles, s):
    """All features are computed on aligned predictions of a single crop."""
    x, idx, area = encode(raw, s, grid.base.adaptive)
    _, reg, cls = grid_predict(grid.net, x)
    priors = stacked(root, raw, tiles, s, OPTIONS)
    area_logit = ((area - 127.5) / 2).clip(-15, 15)
    # These are the frozen selectors learned before the new calibration split.
    stacked_key = read(root / "voting/sensors.json")["sensors"][str(s)]
    current = grid.base.methods[s]
    p = area_logit.copy()
    net = np.sinh(x[:, 10]).clip(-15, 15)
    fallback = ((area - 127.5) / 2.5).clip(-15, 15)
    local_prediction = fallback.copy()
    local_prediction[idx] = net
    if current == "adaptive":
        p = local_prediction
    elif current == "vote":
        p = priors[stacked_key].copy()
    elif current == "average":
        p = (local_prediction + priors[stacked_key]) * 0.5
    elif current != "area":
        raise ValueError("unknown calibration source")
    g = (reg + cls) * 0.5
    mode = grid.methods[s]
    if mode == "average":
        fallback[idx] = g.clip(-15, 15)
        p = 0.5 * (p + fallback)
    elif mode != "current":
        p = fallback
        p[idx] = {"grid": g, "classifier": cls, "regression": reg}[mode].clip(-15, 15)
    group = np.stack([a[idx] for a in tiles], 1).astype(np.float32) - 127.5
    local = np.stack(
        [p[idx], net, reg, cls, area_logit[idx], *(priors[k][idx] for k in OPTIONS)], 1
    ).clip(-15, 15)
    around = windows(p, idx)
    large = around[:, RING]
    centre = local[:, :1]
    stats = np.column_stack(
        [
            np.min(large, 1),
            np.max(large, 1),
            np.min(abs(large), 1),
            np.std(group, 1),
            np.mean(group, 1),
            np.median(group, 1),
            np.std(local, 1),
            np.max(local, 1) - np.min(local, 1),
        ]
    )
    # Include position within the sampling lattice. The absolute pixel and
    # character identifier are deliberately unavailable to this readout.
    features = np.column_stack(
        [
            centre,
            np.arcsinh(local),
            np.tanh(local * 0.5),
            np.arcsinh(local - centre),
            np.arcsinh(group),
            np.arcsinh(stats),
            np.arcsinh(large),
            sensitive(windows(binarize(p), idx)),
            x,
        ]
    )
    return p, idx, features.astype(np.float32)


def sites(root, part):
    start = monotonic()
    if part not in ("cal_train", "cal_validation"):
        raise ValueError("labels reserved for evaluation")
    rows, teacher, tiles = candidates(root, part)
    group, n, _ = GROUPS[part]
    if len(rows) != n or any(split(r["radical"]) != group for r in rows):
        raise ValueError("expected isolated calibration population")
    count = POINTS if part == "cal_train" else len(rows)
    folder = root / "confidence"
    folder.mkdir(exist_ok=True)
    dest = folder / f"{part}.raw"
    grid = Grid(root)
    raw = teacher.images(256)[:count]
    target = {s: teacher.images(s)[:count] for s in LEVELS}
    totals = {str(s): 0 for s in LEVELS}
    with dest.open("xb") as output:
        for i in range(0, count, BATCH):
            sl = slice(i, min(count, i + BATCH))
            for s in LEVELS:
                _, idx, x = patches(root, grid, raw[sl], [a[sl] for a in tiles[s]], s)
                y = target[s][sl]
                data = np.column_stack([x, y[idx], sensitive(windows(y, idx))]).astype(
                    np.float32
                )
                if not np.isfinite(data).all():
                    raise ValueError("incomplete features")
                data.tofile(output)
                totals[str(s)] += len(data)
            if not i % 512:
                print(part, i, totals, round(monotonic() - start, 1), flush=True)
    save_json(
        dest.with_suffix(".json"),
        {
            "parameters": contract(root),
            "rows": count,
            "counts": totals,
            "width": data.shape[1],
            "input": digest(root / f"qa/{part}/tiles.json"),
            "raw": digest(dest),
        },
    )
    print(part, count, totals, data.shape[1], round(monotonic() - start, 1), flush=True)


class Calibrator(nn.Module):
    def __init__(self, columns):
        super().__init__()
        self.model = nn.Sequential(
            nn.Linear(columns, 80),
            nn.SiLU(),
            nn.Linear(80, 48),
            nn.SiLU(),
            nn.Linear(48, 24),
            nn.SiLU(),
            nn.Linear(24, 3),
        )

    def forward(self, x):
        z = self.model(x)
        # Two complementary estimates. The second also predicts how tightly
        # to trust the regression on complicated edges.
        cls = x[:, 0] + z[:, 0]
        residual = x[:, 0] * 0.55 + z[:, 1]
        return cls, residual / (0.15 + F.softplus(z[:, 2])), residual


def loss(net, data):
    x, y, w = data[:, :-2], data[:, -2], data[:, -1]
    cls, reg, mass = net(x)
    expected = (y >= 128).float()
    bce = F.binary_cross_entropy_with_logits
    sign = bce(cls, expected, reduction="none") + 0.65 * bce(
        reg, expected, reduction="none"
    )
    magnitude = F.smooth_l1_loss(mass, y - 127.5, reduction="none")
    return ((sign + 0.055 * magnitude) * (1 + 1.2 * w)).mean()


def read_samples(root, part):
    path = root / f"confidence/{part}.raw"
    meta = read(path.with_suffix(".json"))
    if (
        meta["raw"] != digest(path)
        or meta["parameters"] != contract(root)
        or meta["input"] != digest(root / f"qa/{part}/tiles.json")
    ):
        raise ValueError("different calibration features")
    shape = (sum(meta["counts"].values()), meta["width"])
    return torch.from_numpy(np.memmap(path, np.float32, "c", shape=shape))


@torch.inference_mode()
def predict(net, x):
    if len(x) == 0:
        return np.empty((0, 2), np.float32)
    return (
        torch.cat([torch.stack(net(b)[:2], dim=1) for b in x.split(8192)])
        .numpy()
        .clip(-15, 15)
    )


def measure(pred, y, active):
    value = pred.mean(1)
    ink = y >= 128
    errors = (value >= 0) != ink
    loss = np.logaddexp(0.0, np.where(ink, -value, value))
    return {
        "errors": int(errors.sum()),
        "critical_errors": int(errors[active].sum()),
        "loss": float(loss.mean()),
        "critical_loss": float(loss[active].mean()),
        "score": float(loss[active].mean() + 0.15 * loss.mean()),
    }


def load(root, seed):
    path = root / f"confidence/prob-{seed}.npz"
    doc = read(path.with_suffix(".json"))
    if doc["parameters"] != contract(root) or doc["model"] != digest(path):
        raise ValueError("unknown confidence readout")
    net = Calibrator(doc["columns"])
    with np.load(path, allow_pickle=False) as a:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in a.items()})
    return net.eval()


def train(root, seed, epochs, threads):
    torch.set_num_threads(threads)
    torch.manual_seed(seed)
    start = monotonic()
    path = root / f"confidence/prob-{seed}.npz"
    if path.exists():
        raise FileExistsError(path)
    training = read_samples(root, "cal_train")
    val = read_samples(root, "cal_validation")
    y, active = val[:, -2].numpy(), val[:, -1].numpy() > 0
    cols = val.shape[1] - 2
    net = Calibrator(cols)
    opt = torch.optim.AdamW(net.parameters(), lr=0.0025)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00009)
    initial = measure(val[:, :1].numpy(), y, active)
    print(seed, "prior", initial, flush=True)
    best = np.inf
    history = []
    for ep in range(1, epochs + 1):
        net.train()
        for keys in torch.randperm(len(training)).split(2048):
            score = loss(net, training[keys])
            opt.zero_grad(set_to_none=True)
            score.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
        scheduler.step()
        net.eval()
        stats = measure(predict(net, val[:, :-2]), y, active)
        stats.update(epoch=ep, elapsed=round(monotonic() - start, 1))
        history.append(stats)
        print(seed, stats, flush=True)
        if stats["score"] < best:
            best = stats["score"]
            chosen = ep
            record(path, net)
    save_json(
        path.with_suffix(".json"),
        {
            "parameters": contract(root),
            "columns": cols,
            "seed": seed,
            "initial": initial,
            "history": history,
            "chosen": chosen,
            "model": digest(path),
            "torch": str(torch.__version__),
            "threads": threads,
        },
    )
    check = measure(predict(load(root, seed), val[:, :-2]), y, active)
    if check["score"] != best:
        raise ValueError("could not reproduce confidence model")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=["cal_train", "cal_validation", "train"])
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    a = p.parse_args()
    if a.stage == "train":
        for seed in a.seeds:
            train(a.root, seed, a.epochs, a.threads)
    else:
        sites(a.root, a.stage)
