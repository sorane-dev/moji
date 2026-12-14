"""Learn the spacing of two adjacent components from occupied strips.

Boxes tell us the outer extent. They cannot tell us where two vertical stems
will fall or how much white lies between inward-facing edges. Predict a small
correction using horizontal and vertical ink quantiles and side clearances.
Only training images supply offsets. The model never consumes a full target.
"""

import argparse
import json
from pathlib import Path
import time
import copy
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import seed_all, save_weights, load_weights, ema_update
from pieces_data import STYLES, Pieces
from sources import ROOT

cv2.setNumThreads(1)
TICKS = (0.03125 + np.arange(16, dtype="float32") * 0.0625)[:, None]


def projection(v):
    # Whole-column coverage and inverse CDF at fixed fractions of total ink.
    s = v.sum(0, dtype="float32") * (1.0 / 255.0)
    c = np.cumsum(s)
    q = np.interp(TICKS[:, 0] * c[-1], np.r_[0, c], np.arange(129)).astype("float32")
    return s, q


def markers(im):
    return np.stack([projection(grid)[1] for grid in (im, im.T)])


def measure(im):
    desc = []
    xy = []
    m = im >= 128
    for v, q in [(im, m), (im.T, m.T)]:
        dens, values = projection(v)
        xy.append(values)
        turn = np.count_nonzero(q[:, 1:] != q[:, :-1], 1)
        extent = (
            np.stack([q.argmax(1), q[:, ::-1].argmax(1), q.sum(1), turn], 0)
            .reshape(4, 16, 8)
            .mean(2)
        )
        desc.extend([values, np.diff(values), dens.reshape(32, 4).mean(1), extent.ravel()])
    return np.concatenate(desc), np.stack(xy)


def clearance(a, b):
    # Signed horizontal distance from ink at left to ink at right in each row.
    y = a >= 128
    z = b >= 128
    support = y.any(1) & z.any(1)
    rim = y[:, ::-1].argmax(1) + z.argmax(1) - 128
    local = rim[support]
    intervals = np.where(support, rim, 128).reshape(16, 8)
    below = np.array(
        [(local < v).mean() if len(local) else 0 for v in [-2, 0, 1, 2, 3, 5, 8, 12, 18]]
    )
    if not len(local):
        local = np.array([55.0])
    return np.r_[
        intervals.min(1).clip(-12, 24),
        support.reshape(16, 8).mean(1),
        np.percentile(local, [0, 3, 10, 25, 50, 75, 90]),
        below,
    ]


def information(plane, flags, boxes):
    turn = bool(flags[1])
    images = plane.swapaxes(-1, -2) if turn else plane
    props = images[1]
    record = [flags, boxes.ravel(), clearance(*props)]
    centroids = []
    for p in props:
        stats, q = measure(p)
        record.append(stats)
        centroids.append(q)
    # Shift of a few key stripes between the independent and role rendering.
    v = np.stack(centroids)
    for a, b in zip(v, images[0]):
        record.append((markers(b) - a).clip(-20, 20).ravel())
    return np.concatenate(record).astype("float32"), v


def target(source, truth):
    # Least squares maps the quantiles of black mass, with shrinkage on scale.
    # The output is in pixel units: translation at the source's centre of
    # gravity, and change in width per thirty two design pixels.
    delta = (truth - source).clip(-9.0, 9.0)
    rel = source - source.mean(-1, keepdims=True)
    scale = (rel * delta).sum(-1) / ((rel**2).sum(-1) + 720.0)
    dx = delta.mean(-1).clip(-6.0, 6.0)
    return np.concatenate([dx, scale.clip(-0.14, 0.14) * 32.0], -1).ravel()


def convert(args):
    root, style, split = args
    data = Pieces(root)
    rows = data.rows[split]
    path = data.folder / (STYLES[style] + "-" + split)
    planes = np.load(path / "input.npy", mmap_mode="r")
    idx = np.load(path / "meta.npz")
    boxes, ids = idx["box"], idx["donor"]
    if split == "train":
        labels = np.load(data.folder / (STYLES[style] + "-parts.npy"), mmap_mode="r")
        quality = np.load(data.folder / (STYLES[style] + "-boxes.npz"))["flags"]
    else:
        from pieces_layout import Cases
        from pieces_seam import candidate, bounds, crop, signature, roles, build_priors

        cases = Cases(data, style)
        priors = build_priors(cases.boxdata["desc"], cases.box, cases.train)
    features = []
    offsets = []
    for i, (_, q, _) in enumerate(rows):
        turn = q[0] == "⿱"
        flag = np.array([style, float(turn), *map(float, ids[i] >= 0)])
        x, pos = information(planes[i], flag, boxes[i])
        if split == "train":
            known = labels[i]
        else:
            raw = [cases.raw(turn, c) for c in q[1:]]
            ref = [signature(crop(v, bounds(v))) for v in raw]
            known = candidate(cases.raw(turn, rows[i][0]), ref, [priors.get(k) for k in roles(q)])[
                1
            ]
        y = target(pos, np.stack([markers(a) for a in known]))
        features.append(x)
        offsets.append(y)
    folder = root / "rhythm"
    folder.mkdir(exist_ok=True, parents=True)
    out = folder / f"{style}-{split}.npz"
    np.savez(
        out,
        x=np.asarray(features, "float32"),
        y=np.asarray(offsets, "float32"),
        weight=np.where(quality, 1.0, 0.58).astype("float32")
        if split == "train"
        else np.ones(len(rows), "float32"),
    )
    print(style, split, len(rows), "preprocessed", flush=True)


def stack(folder, split):
    files = [np.load(folder / f"{i}-{split}.npz") for i in range(2)]
    return [
        torch.from_numpy(np.concatenate([item[k] for item in files])) for k in ["x", "y", "weight"]
    ]


class Spacing(nn.Module):
    def __init__(self, n):
        super().__init__()
        self.register_buffer("mu", torch.zeros(n))
        self.register_buffer("sd", torch.ones(n))
        self.model = nn.Sequential(
            nn.Linear(n, 256),
            nn.SiLU(),
            nn.Dropout(0.16),
            nn.Linear(256, 192),
            nn.SiLU(),
            nn.Dropout(0.10),
            nn.Linear(192, 96),
            nn.SiLU(),
            nn.Linear(96, 8),
        )

    def forward(self, x):
        return self.model(((x - self.mu) / self.sd).clip(-4.5, 4.5))


def train(a):
    seed_all(a.seed)
    torch.set_num_threads(2)
    folder = a.root / "rhythm"
    x, y, w = stack(folder, "train")
    vx, vy, _ = stack(folder, "val")
    net = Spacing(x.shape[1])
    net.mu.copy_(x.mean(0))
    net.sd.copy_(x.std(0).clamp_min(0.01))
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=0.06)
    meta = dict(dim=x.shape[1], steps=a.steps, seed=a.seed, lr=a.lr)
    (folder / "config.json").write_text(json.dumps(meta))
    base = vy.abs().mean().item()
    best = 99
    t = time.time()
    for k in range(1, a.steps + 1):
        idx = torch.randint(0, len(x), (256,))
        pred = net(x[idx])
        loss = (w[idx, None] * F.smooth_l1_loss(pred, y[idx], beta=0.72, reduction="none")).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0)
        opt.param_groups[0]["lr"] = float(
            a.lr * min(1, k / 200) * (0.12 + 0.88 * np.cos(k / a.steps * np.pi / 2) ** 2)
        )
        opt.step()
        if k % 2 == 0:
            ema_update(ema, net, min(0.984, 1.0 - 2.0 / (k + 2)))
        if k % 300 == 0 or k == a.steps:
            score = (ema(vx) - vy).abs().mean().item()
            row = dict(
                step=k,
                mae=score,
                base=base,
                loss=float(loss.detach()),
                seconds=round(time.time() - t, 2),
            )
            print(row, flush=True)
            if score < best:
                best = score
                (folder / "best.json").write_text(json.dumps(row))
                save_weights(ema, folder)


def load_rhythm(root):
    folder = root / "rhythm"
    dim = json.loads((folder / "config.json").read_text())["dim"]
    return load_weights(Spacing(dim), folder / "model.safetensors", "cpu")


@torch.inference_mode()
def fit(net, plane, flags, box):
    x, pos = information(plane, flags, box)
    raw = net(torch.from_numpy(x[None]))[0].numpy().reshape(2, 4)
    t = raw[:, :2].clip(-4.0, 4.0)
    scale = (raw[:, 2:] / 32).clip(-0.11, 0.11)
    return pos.mean(-1), t, scale


def adjust_position(paths, turn, params, amount=1.0):
    centers, t, scale = params
    result = []
    for part, origin, offset, s in zip(paths, centers, t, scale, strict=True):
        if turn:
            origin, offset, s = origin[::-1], offset[::-1], s[::-1]
        result.append([(ops, p + amount * (offset + (p - origin) * s)) for ops, p in part])
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--prepare", action="store_true")
    p.add_argument("--steps", type=int, default=6000)
    p.add_argument("--lr", type=float, default=0.0018)
    p.add_argument("--seed", type=int, default=727030)
    a = p.parse_args()
    if a.prepare:
        with ProcessPoolExecutor(max_workers=2) as pool:
            list(
                pool.map(
                    convert, [(a.root, i, split) for split in ("val", "train") for i in range(2)]
                )
            )
    train(a)
