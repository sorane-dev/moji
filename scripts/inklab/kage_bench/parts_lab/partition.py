"""Infer a two-part layout from ink. Training never sees GJ or a reference font.

The recognizer handles identity. This model only predicts whether the
component arrangement is left/right or top/bottom and attributes each
printed ink pixel to one side. It makes no claim about enclosed structures.
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from blocks import load_weights, pack, save_weights, seed_all, unpack
from cool import pace
from torch import nn
from torch.nn import functional as F

from . import HOME
from .encoder import Stem


class Split(nn.Module):
    def __init__(self, w=24):
        super().__init__()
        self.a = Stem(16, w)
        self.b = Stem(w * 4, w * 2)
        self.c = Stem(w * 8, w * 4)
        self.dense = nn.Sequential(
            nn.Flatten(), nn.LayerNorm(64 * w), nn.Linear(64 * w, w * 8), nn.SiLU()
        )
        self.decision = nn.Linear(8 * w, 2)
        self.context = nn.Linear(w * 8, w * 32)
        self.merge = Stem(w * 6, w * 4)
        self.fine = Stem(w * 3, 4 * w)
        self.tip = Stem(w * 2, w)
        self.output = nn.Linear(w, 32)

    def forward(self, x):
        a = self.a(pack((x[..., None] - 0.2) * 3, 4))
        b = self.b(pack(a))
        c = self.c(pack(b))
        z = self.dense(c)
        ctx = self.context(z).reshape(len(z), 4, 4, -1)
        body = self.merge(torch.cat([ctx, c], -1))
        neck = self.fine(torch.cat([unpack(body), b], -1))
        logits = self.output(self.tip(torch.cat([unpack(neck), a], -1)))
        return self.decision(z), unpack(logits, 4).permute(0, 3, 1, 2)


def restore(where, device):
    cfg = json.loads((where / "config.json").read_bytes())
    return load_weights(Split(cfg["width"]), where / "model.safetensors", device)


@torch.no_grad()
def infer(model, ink, batch=128):
    device = next(model.parameters()).device
    prob, maps = [], []
    for j in range(0, len(ink), batch):
        z = torch.as_tensor(ink[j : j + batch], device=device)
        a, b = model(z.float() / 255 if z.dtype == torch.uint8 else z)
        prob.append(a.softmax(1).cpu().numpy())
        maps.append(b.sigmoid().cpu().numpy())
        pace(device)
    return np.vstack(prob), np.vstack(maps)


def augment(images):
    n, _, h, _ = images.shape
    device = images.device
    vec = torch.linspace(-1 + 1 / h, 1 - 1 / h, h, device=device)
    grid = torch.stack(torch.meshgrid(vec, vec, indexing="xy"), -1)
    p = torch.rand((n, 1, 1, 11), device=device) * 2 - 1
    # Preserve the assignment of actual ink, including overhanging parts.
    flow = (
        p[..., :2] * 0.055
        + grid * p[..., 2:4] * 0.064
        + grid.flip(-1) * p[..., 4:6] * 0.025
        + (1 - grid.abs()) * p[..., 6:8] * 0.065
    )
    inp = F.grid_sample(images, grid + flow, align_corners=False)
    grow = F.max_pool2d(inp, 3, 1, 1)
    out = inp + (grow - inp) * p[..., 8:9].abs() * 0.33
    return ((out - p[..., 9:10] * 0.055) * (1.18 + 0.36 * p[..., 10:])).clamp(0, 1)


def train(a):
    seed_all(a.seed)
    t = time.monotonic()
    folder = a.out
    folder.mkdir(exist_ok=True, parents=True)
    device = a.device
    with np.load(HOME / "layout.npz") as lib:
        entries = lib["entry"]
        data = torch.as_tensor(np.stack([lib["src"], lib["first"]], 1), device=device)
    good, side = entries[:, 6] == 0, entries[:, 2]
    sides = torch.as_tensor(side, device=device, dtype=torch.long)
    keys = [np.flatnonzero(good & (side == i)) for i in (0, 1)]
    val = np.flatnonzero((entries[:, 6] == 1) & (entries[:, 7] == 1))
    print("layout examples", list(map(len, keys)), len(val), flush=True)
    truth = side[val]
    mask = data[val].cpu().numpy()
    # Ignore white paper when scoring assignment.
    weights = mask[:, 0].astype(np.float64)
    desired = mask[:, 1].astype(np.float64) * 2 > weights

    def sample(n):
        ix = np.concatenate([np.random.choice(k, size=n // 2) for k in keys])
        idx = torch.as_tensor(ix, device=device)
        return augment(data[idx].float() / 255), sides[idx]

    model = Split(a.width).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, a.lr, total_steps=a.steps, pct_start=0.06
    )
    best = -1
    log = []
    for j in range(1, a.steps + 1):
        model.train()
        opt.zero_grad(set_to_none=True)
        inp, labels = sample(a.batch)
        axis, maps = model(inp[:, 0])
        select = maps[torch.arange(len(inp), device=device), labels]
        total = inp[:, 0]
        target = (inp[:, 1] / total.clamp(min=0.02)).clamp(0, 1)
        attribution = (
            F.binary_cross_entropy_with_logits(
                select, target, weight=total, reduction="sum"
            )
            / total.sum()
        )
        loss = F.cross_entropy(axis, labels) + 4 * attribution
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
        opt.step()
        sched.step()
        pace(device)
        if j in (1, 25, 100, a.steps) or j % a.check == 0:
            model.eval()
            prob, m = infer(model, mask[:, 0])
            predicted = prob.argmax(1)
            hit = predicted == truth
            ok = (m[np.arange(len(m)), truth] > 0.5) == desired
            pixel = (weights * ok).sum((1, 2)) / weights.sum((1, 2))
            val = float((hit * pixel).mean())
            report = {
                "step": j,
                "loss": float(loss.detach()),
                "layout": float(hit.mean()),
                "pixel": float(pixel.mean()),
                "both": val,
            }
            log.append(report)
            print(round(time.monotonic() - t, 1), report, flush=True)
            if not np.isfinite(report["loss"]):
                raise FloatingPointError("partition failed")
            if val > best:
                best = val
                save_weights(model, folder)
                (folder / "config.json").write_text(
                    json.dumps(
                        {**vars(a), "out": folder.name, "selected": report}, indent=2
                    )
                    + "\n"
                )
            (folder / "trace.json").write_text(json.dumps(log, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=HOME / "split")
    p.add_argument("--device", default="cuda")
    p.add_argument("--batch", type=int, default=128)
    p.add_argument("--steps", type=int, default=7200)
    p.add_argument("--check", type=int, default=240)
    p.add_argument("--width", type=int, default=24)
    p.add_argument("--lr", type=float, default=0.002)
    p.add_argument("--seed", type=int, default=817)
    train(p.parse_args())
