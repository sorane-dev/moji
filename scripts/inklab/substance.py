"""How much ink should remain after a component changes its role?

Regress the change in log ink area relative to anisotropic compression.
Use only compound training images for the response. Input features are
computed from isolated parts and a pair of rectangles at inference time.
"""

import argparse
import copy
import json
from pathlib import Path
import time

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import seed_all, save_weights, ema_update, load_weights
from cubic import turn_box
from pieces_data import Pieces
from pieces_layout import Cases
from pieces_seam import bounds
from sources import ROOT


def features(ink):
    b = bounds(ink)
    wh = b[2:] - b[:2]
    mass = ink.sum() / 255.0
    stats = [*wh, mass / wh.prod()]
    raw = ink >= 128
    for m in [raw, raw.T]:
        x = np.diff(np.pad(m.astype("int16"), ((0, 0), (1, 1))), axis=1)
        lo = np.nonzero(x > 0)[1]
        hi = np.nonzero(x < 0)[1]
        runs = hi - lo
        crossings = (x == 1).sum(1)
        stats.extend([len(lo), crossings.std(), crossings.max(), mass / max(1, len(lo))])
        stats.extend(np.quantile(runs, [0.1, 0.25, 0.40, 0.60, 0.8]))
    return wh, float(mass), np.array(stats, "float32")


def inputs(a, b, boxes, style, turn, side):
    box = turn_box(boxes[side], turn)
    span = box[2:] - box[:2]
    scale = span / np.maximum(1.0, a[0])
    nominal = max(1.0, a[1] * scale.prod())
    stats = [
        style,
        int(turn),
        side,
        *box,
        *span,
        *scale,
        scale.prod(),
        nominal / 16384.0,
        *a[2],
        *b[2],
    ]
    return np.array(stats, "float32"), nominal


def pair(cases, q, boxes, cache=None):
    turn = q[0] == "⿱"
    parts = []
    for c in q[1:]:
        if cache is not None and c in cache:
            val = cache[c]
        else:
            val = features(cases.raw(False, c))
            if cache is not None:
                cache[c] = val
        parts.append(val)
    return [inputs(parts[i], parts[1 - i], boxes, cases.style, turn, i) for i in (0, 1)]


def training(root):
    source = Pieces(root)
    rows = []
    for style in (0, 1):
        cases = Cases(source, style)
        cache = {}
        areas = cases.parts.sum((2, 3)) / 255.0
        for j, (_, q, _) in enumerate(cases.train):
            for i, (x, nominal) in enumerate(pair(cases, q, cases.box[j], cache)):
                ratio = np.log((areas[j, i] + 0.1) / nominal)
                if abs(ratio) < 1.25:
                    rows.append((x, ratio, 1.0 if cases.coherent[j] else 0.42))
    return [np.asarray(v, "float32") for v in zip(*rows)]


class Amount(nn.Module):
    def __init__(self, n):
        super().__init__()
        self.register_buffer("mu", torch.zeros(n))
        self.register_buffer("sd", torch.ones(n))
        self.M = nn.Sequential(
            nn.Linear(n, 96),
            nn.SiLU(),
            nn.Linear(96, 64),
            nn.SiLU(),
            nn.Dropout(0.05),
            nn.Linear(64, 32),
            nn.SiLU(),
            nn.Linear(32, 1),
        )

    def forward(self, x):
        return self.M(((x - self.mu) / self.sd).clip(-4, 4)).squeeze(-1) * 0.18 + 0.18


def train(a):
    seed_all(a.seed)
    torch.set_num_threads(1)
    folder = a.root / "substance"
    folder.mkdir(exist_ok=True, parents=True)
    t = time.time()
    x, y, w = map(torch.from_numpy, training(a.root))
    net = Amount(x.shape[1])
    net.mu.copy_(x.mean(0))
    net.sd.copy_(x.std(0).clamp_min(0.001))
    ema = copy.deepcopy(net).requires_grad_(False).eval()
    config = dict(dim=x.shape[1], n=len(x), steps=a.steps, seed=a.seed)
    print("fit", config, "seconds", round(time.time() - t, 2), flush=True)
    (folder / "config.json").write_text(json.dumps(config, indent=1))
    opt = torch.optim.AdamW(net.parameters(), lr=0.002, weight_decay=0.03, foreach=True)
    for i in range(1, a.steps + 1):
        ids = torch.randint(len(x), (512,))
        value = net(x[ids])
        loss = (F.smooth_l1_loss(value, y[ids], beta=0.06, reduction="none") * w[ids]).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.param_groups[0]["lr"] = float(
            0.002 * (0.1 + 0.9 * np.cos(i / a.steps * np.pi / 2) ** 2)
        )
        opt.step()
        if i % 4 == 0:
            ema_update(ema, net, min(0.974, 1 - 4.0 / (i + 4)))
        if i % 1600 == 0:
            print(
                i,
                "training abs log error",
                float((ema(x) - y).abs().mean()),
                "seconds",
                round(time.time() - t, 2),
                flush=True,
            )
    save_weights(ema, folder)


def load_amount(root):
    folder = root / "substance"
    n = json.loads((folder / "config.json").read_text())["dim"]
    return load_weights(Amount(n), folder / "model.safetensors", "cpu")


@torch.inference_mode()
def dosage(net, cases, q, boxes):
    x, nominal = zip(*pair(cases, q, boxes))
    data = np.stack(x)
    ratio = net(torch.from_numpy(data)).numpy().clip(-0.27, 0.78)
    return np.asarray(nominal) * np.exp(ratio), data[:, 9:11]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--seed", type=int, default=83177)
    p.add_argument("--steps", type=int, default=8000)
    train(p.parse_args())
