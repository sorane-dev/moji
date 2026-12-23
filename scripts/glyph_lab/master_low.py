"""Learn small-size ink at requested weights from the regular and proposed masks."""

import argparse
import time
from pathlib import Path

import numpy as np
import torch
from comparison import read
from master_data import MORE_WEIGHTS, WEIGHTS, dataset, location
from metrics import save_json
from phase import record
from pixel_net import predict
from pixel_vote import CONTEXT, extract, windows
from prepare import digest
from torch import nn
from torch.nn import functional as F
from weight import AUDIT

BAND = {24: 42, 48: 55}


class Small(nn.Module):
    """Predict a robust mean and positive scale for each of the nine grid phases."""

    def __init__(self, s, width=24, *, style_condition=False):
        super().__init__()
        self.style_condition = style_condition
        self.net = nn.Sequential(
            nn.Conv2d(16, width, 3, bias=False),
            nn.BatchNorm2d(width),
            nn.SiLU(),
            nn.Conv2d(width, width, 3, bias=False),
            nn.BatchNorm2d(width),
            nn.SiLU(),
            nn.Conv2d(width, 16, 3, padding=1, bias=False),
            nn.BatchNorm2d(16),
            nn.SiLU(),
        )
        n = (CONTEXT[s] // 2 - 4) ** 2 * 16
        self.head = nn.Sequential(
            nn.Linear(n + 3 + int(style_condition), 96), nn.SiLU(), nn.Linear(96, 18)
        )

    def forward(self, observations, phase, area, weight):
        n = len(area)
        folded = F.pixel_unshuffle(observations.float() / 127.5 - 1, 2)
        x = torch.cat((folded, 1 - folded.abs()), dim=1)
        local = self.net(x.contiguous(memory_format=torch.channels_last))
        pos = (weight.float() - 400) / 300
        condition = torch.stack(((area - 127.5) / 12, pos, pos.abs()), dim=1)
        if self.style_condition:
            condition = torch.cat((condition, (pos[:, None] == 0).float()), 1)
        x = torch.cat((local.permute(0, 2, 3, 1).flatten(1), condition), dim=1)
        z = self.head(x).view(n, 9, 2)
        selected = z.gather(1, phase.long()[:, None, None].expand(-1, 1, 2))[:, 0]
        return area + 8 * selected[:, 0], 0.5 + F.softplus(selected[:, 1] + 2.0)


def objective(values, y, priority=None):
    value, scale = values
    dev = F.smooth_l1_loss(value, y, reduction="none", beta=1.5)
    robust = (dev / (scale * 1.6) + scale.log()).mean()
    sign = F.binary_cross_entropy_with_logits(
        (value - 127.5) / scale, (y >= 128).float(), weight=priority
    )
    return sign + 0.16 * robust + 0.03 * dev.mean()


def features(source, base, s, weight):
    if (
        s not in BAND
        or not 300 <= weight <= 700
        or source.shape != base.shape
        or source.dtype != np.uint8
    ):
        raise ValueError("unsupported master conditions")
    (b, phase, area), idx, whole = windows(base, s, BAND[s])
    n = idx[0]
    obs = np.stack((extract(source, s, idx), b), axis=1)
    return (obs, phase, area, np.full(len(n), weight, np.int16)), idx, whole


def batches(data, s, train, rng, refine=False):
    _, source, coarse, targets = data
    anchors = (MORE_WEIGHTS if refine else WEIGHTS) if train else AUDIT
    for i, w in enumerate(anchors):
        if not train and w not in (300, 700):
            continue
        for j in range(0, len(source), 32):
            sl = slice(j, j + 32)
            x, idx, _ = features(source[sl], coarse[sl, i], s, w)
            # Subsampling depends only on the proposed mask.
            take = slice(None)
            if train and len(idx[0]) > 64 * len(source[sl]):
                take = rng.choice(len(idx[0]), 64 * len(source[sl]), replace=False)
            obs = tuple(v[take] for v in x)
            if refine:
                from critical import RING, sensitive
                from critical import windows as neighbourhood

                patch = neighbourhood(targets[s][sl, i], idx)[take]
                single = (patch[:, RING] < 128).all(axis=1) & (patch[:, 4] >= 128)
                priority = 1.0 + 1.7 * sensitive(patch) + 2.8 * single
                obs = (*obs, priority.astype(np.float32))
            yield obs + (targets[s][sl, i][idx][take],)


def collect(data, s, training, rng, refine=False):
    return [
        torch.from_numpy(np.concatenate(parts))
        for parts in zip(*batches(data, s, training, rng, refine), strict=True)
    ]


def forecast(model, source, base, s, w):
    blocks = []
    for j in range(0, len(source), 48):
        sl = slice(j, j + 48)
        x, idx, area = features(source[sl], base[sl], s, w)
        mean, scale = predict(model, x)
        logit = (area - 127.5) / 6
        logit[idx] = (mean - 127.5) / scale
        blocks.append(logit.clip(-15, 15))
    return np.concatenate(blocks)


@torch.inference_mode()
def validate(model, valid):
    x = [v.numpy() for v in valid[:-1]]
    y = valid[-1].numpy()
    mean, scale = predict(model, x)
    logits = (mean - 127.5) / scale
    bce = np.logaddexp(0, np.where(y >= 128, -logits, logits))
    return {
        "bce": float(bce.mean()),
        "flips": int(np.count_nonzero((logits >= 0) != (y >= 128))),
        "base_flips": int(np.count_nonzero((x[2] >= 127.5) != (y >= 128))),
        "n": len(y),
        "mae": float(np.abs(mean - y).mean()),
    }


def path_for(root, s, refine=False):
    return root / ("master/refined" if refine else "master") / f"low{s}.npz"


def load(root, s, refine=False):
    path = path_for(root, s, refine)
    meta = read(path.with_suffix(".json"))
    if (
        meta["model"] != digest(path)
        or meta["s"] != s
        or meta["weights"] != list(MORE_WEIGHTS if refine else WEIGHTS)
        or meta["band"] != BAND[s]
    ):
        raise ValueError("bad low-size calibration")
    model = Small(s, meta["width"])
    with np.load(path, allow_pickle=False) as ckpt:
        model.load_state_dict({k: torch.from_numpy(v) for k, v in ckpt.items()})
    return model.to(memory_format=torch.channels_last).eval()


def train(root, s, epochs, width, threads, refine=False):
    path = path_for(root, s, refine)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    start = time.monotonic()
    rng = np.random.default_rng(3601 + s)
    torch.set_num_threads(threads)
    torch.manual_seed(55059 + s)
    valid = collect(dataset(root, "validation"), s, False, rng)
    part = "extra" if refine else "train"
    train = collect(dataset(root, part), s, True, rng, refine)
    n = len(train[0])
    print(s, n, "preparation", round(time.monotonic() - start, 2), flush=True)
    net = (
        load(root, s)
        if refine
        else Small(s, width).to(memory_format=torch.channels_last)
    )
    if refine and net.net[0].out_channels != width:
        raise ValueError("inconsistent low-resolution width")
    optim = torch.optim.AdamW(net.parameters(), lr=0.00042 if refine else 0.0019)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(
        optim, epochs, eta_min=0.00003 if refine else 0.00007
    )
    history = []
    best = float("inf")
    for epoch in range(1, epochs + 1):
        net.train()
        for ix in torch.randperm(n).split(768):
            if len(ix) < 2:
                continue
            *x, y = [torch.index_select(v, 0, ix) for v in train]
            priority = x.pop() if refine else None
            value = objective(net(*x), y.float(), priority)
            optim.zero_grad(set_to_none=True)
            value.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 2.0, error_if_nonfinite=True
            )
            optim.step()
        sched.step()
        scores = validate(net.eval(), valid)
        history.append(
            {"epoch": epoch, "seconds": round(time.monotonic() - start, 2), **scores}
        )
        print(s, history[-1], flush=True)
        if scores["bce"] < best:
            record(path, net)
            best = scores["bce"]
            chosen = epoch
    save_json(
        path.with_suffix(".json"),
        {
            "model": digest(path),
            "training": digest(location(root, part) / "dataset.json"),
            "validation": digest(location(root, "validation") / "dataset.json"),
            "weights": list(MORE_WEIGHTS if refine else WEIGHTS),
            **({"parent": digest(path_for(root, s))} if refine else {}),
            "validation_weights": [300, 700],
            "s": s,
            "band": BAND[s],
            "width": width,
            "threads": threads,
            "n": n,
            "history": history,
            "chosen": chosen,
            "torch": str(torch.__version__),
        },
    )
    if not np.isclose(validate(load(root, s, refine), valid)["bce"], best, rtol=1e-6):
        raise ValueError("saved checkpoint disagrees with validation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("size", type=int, choices=tuple(BAND))
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--width", type=int, default=24)
    parser.add_argument("--refine", action="store_true")
    a = parser.parse_args()
    train(a.root, a.size, a.epochs, a.width, a.threads, a.refine)
