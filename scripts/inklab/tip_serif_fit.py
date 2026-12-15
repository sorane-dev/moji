"""Learn a second, rise-conditioned pass over a horizontal stroke."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from blocks import seed_all, save_weights
from cool import pace
from sources import ROOT
from tip_serif_path import Shape, Set
from tip_matrix import Matrix


def run(o):
    seed_all(o.seed)
    rng = np.random.default_rng(o.seed)
    base = o.root / "nibs"
    dest = base / o.out
    dest.mkdir(exist_ok=True, parents=True)
    m = Matrix(o.root)
    args = dict(opening=o.opening)
    net = Shape(**args).to(o.device)
    tests = [Set(base, j, "parallel", m, o.device, 4096) for j in ["dev", "valid"]]
    data = Set(base, "train", "parallel", m, o.device)
    options = vars(o).copy()
    del options["root"]
    cfg = dict(options=options, network=args, source=data.info, basis=m.stamp, rows=data.n)
    print("rows", data.n)
    opt = torch.optim.AdamW(net.parameters(), lr=o.lr, weight_decay=0.025)
    phase = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=o.lr, total_steps=o.steps, pct_start=0.12
    )
    best = 1e6
    log = []
    t = monotonic()
    loss_weight = torch.tensor(
        [1.0 - o.seat, o.accuracy, 0.35, 2.0, 0.36, 0.13, 1.7, o.shaft, o.seat], device=o.device
    )
    cfg["loss"] = loss_weight.tolist()
    for i in range(o.steps + 1):
        if i:
            net.train()
            idx = rng.integers(data.n, size=o.batch)
            ids = torch.as_tensor(idx, device=o.device)
            v = data.losses(net, ids, o.teacher)
            loss = (v.mean(0) * loss_weight).sum()
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 4.0)
            opt.step()
            phase.step()
            pace(o.device)
        if i % o.every == 0 or i == o.steps:
            vals = np.stack([test.check(net) for test in tests])
            risk = float(
                (vals[0] + 0.35 * vals[1])
                @ np.array([1, 0.55, 0.3, 1, 0.1, 0, 0, min(o.shaft, 0.65), 0])
            )
            log.append([i, risk, vals.tolist()])
            print(
                i,
                round(risk, 3),
                *[v[[0, 1, 2, 3, 7]].astype(float).round(3).tolist() for v in vals],
                round(monotonic() - t, 1),
                flush=True,
            )
            if risk < best:
                save_weights(net, dest)
                cfg["selected"] = i
                best = risk
            (dest / "config.json").write_text(json.dumps(dict(**cfg, history=log), indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--seed", type=int, default=54367)
    p.add_argument("--batch", type=int, default=512)
    p.add_argument("--steps", type=int, default=5400)
    p.add_argument("--every", type=int, default=450)
    p.add_argument("--out", default="serif-shape")
    p.add_argument("--opening", action="store_true")
    p.add_argument("--shaft", type=float, default=0.0)
    p.add_argument("--seat", type=float, default=0.0)
    p.add_argument("--accuracy", type=float, default=0.65)
    p.add_argument("--teacher", type=float, default=0.28)
    p.add_argument("--lr", type=float, default=0.0013)
    run(p.parse_args())
