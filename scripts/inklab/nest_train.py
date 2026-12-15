"""Learn contextual layout. Select only on the deeper validation queries."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json

import numpy as np
import torch

from blocks import seed_all, save_weights
from cool import pace
from nest_batches import Batches
from nest_model import Layout, geometry, apply, objective
from nest_flux import raster
from sources import ROOT


def reduce(v, n):
    if n == v.shape[-1]:
        return v
    return v.reshape(len(v), n, v.shape[-2] // n, n, v.shape[-1] // n).mean((2, 4))


def evaluate_one(im, t):
    return torch.minimum(im, t).sum((1, 2)) / torch.maximum(im, t).sum((1, 2)).clamp_min(0.001)


@torch.no_grad()
def validate(b, ids, m, batch, fn=None, n=64):
    m.eval()
    values = []
    for seq in b.sequence(ids, batch):
        z = b.batch(seq, True, True)
        if fn:
            xy = fn(m, z)
        else:
            _, r = m(z)
            xy = apply(z, geometry(z["base"], r))
        im = raster(xy, z["flags"], n, 6).clamp(0, 1)
        values.append(evaluate_one(im, reduce(z["ink"], n)).cpu().numpy())
        pace(b.device)
    a = np.concatenate(values)
    sel = b.tags[ids, 5] >= 3
    return {
        "score": float(a[sel].mean()),
        "binary": float(a[~sel].mean()),
        "gothic": float(a[sel & (b.tags[ids, 0] == 0)].mean()),
        "mincho": float(a[sel & (b.tags[ids, 0] == 1)].mean()),
    }


def train(opts):
    t0 = monotonic()
    seed_all(opts.seed)
    device = opts.device
    batch = opts.batch
    path = opts.root / "nest" / opts.out
    path.mkdir(parents=True, exist_ok=True)
    arch = {"blind": opts.blind, "depth": opts.depth, "d": opts.width}
    b = Batches(opts.root, device)
    train = b.subset("train")
    train = train[b.cpu["target"][train, :, -1].sum(1) > 0]
    val = b.subset("val", True)
    model = Layout(**arch).to(device)
    print(len(train), len(val), "network", sum(p.numel() for p in model.parameters()))
    opt = torch.optim.AdamW(model.parameters(), lr=opts.lr, weight_decay=0.042)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt,
        max_lr=opts.lr,
        epochs=opts.epochs,
        steps_per_epoch=(len(train) + batch - 1) // batch,
        pct_start=0.09,
        div_factor=5.0,
        final_div_factor=20.0,
    )
    rng = np.random.default_rng(opts.seed)
    best = -1.0
    log = []
    cfg = {"arch": arch, "inputs": b.cfg, "options": vars(opts).copy()}
    del cfg["options"]["root"]
    for epoch in range(1, opts.epochs + 1):
        model.train()
        scores = []
        for ids in b.sequence(train, batch, rng):
            z = b.batch(ids)
            _, r = model(z)
            loss = objective(z, r)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 0.85)
            opt.step()
            sched.step()
            scores.append(loss.detach())
            pace(device)
        stats = validate(b, val, model, batch)
        entry = {"epoch": epoch, "loss": float(torch.stack(scores).mean()), **stats}
        log.append(entry)
        print(
            epoch,
            *(f"{k} {v:.5f}" for k, v in entry.items() if k != "epoch"),
            round(monotonic() - t0, 1),
        )
        if stats["score"] > best:
            best = stats["score"]
            save_weights(model, path)
            (path / "config.json").write_text(json.dumps({**cfg, "best": entry}, indent=1) + "\n")
        (path / "log.json").write_text(json.dumps(log, indent=1) + "\n")


def parser():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--out", default="layout")
    p.add_argument("--seed", default=630521, type=int)
    p.add_argument("--epochs", default=28, type=int)
    p.add_argument("--width", default=96, type=int)
    p.add_argument("--depth", default=3, type=int)
    p.add_argument("--batch", default=512, type=int)
    p.add_argument("--lr", default=0.0024, type=float)
    p.add_argument("--blind", action="store_true")
    return p


if __name__ == "__main__":
    train(parser().parse_args())
