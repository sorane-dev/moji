"""Train an interactive endpoint control, independently from the main flow."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from blocks import seed_all, save_weights
from cool import pace
from sources import ROOT
from tip_aim import Jobs, Aim, apply, pairs


@torch.no_grad()
def validate(model, bank, ids):
    model.eval()
    matrices = []
    for j in range(0, len(ids), 512):
        change, target, goal, move, axis, x = apply(model, bank, ids[j : j + 512])
        # Geometric baseline: translate the interior, easing to zero at both joins.
        t = torch.linspace(0, 1, 97, device=x.device)
        naive = torch.sin(torch.pi * t)[None, :, None] * move[:, None]
        matrices.append(
            torch.stack(
                [
                    move.norm(dim=1),
                    goal.norm(dim=1),
                    target.norm(dim=2).mean(1),
                    (naive - target).norm(dim=2).mean(1),
                    (change - target).norm(dim=2).mean(1),
                ],
                dim=1,
            )
        )
        pace(bank.device)
    data = torch.cat(matrices).cpu().numpy()
    role = bank.tags[ids[:, 0], 3]
    return [np.round(data[role == k].mean(0).astype(float), 4).tolist() for k in range(4)]


def train(a):
    now = monotonic()
    dest = a.root / "nibs" / a.out
    dest.mkdir(parents=True, exist_ok=True)
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    bank = Jobs(a.root, a.device)
    groups = bank.groups(0)
    val = bank.groups(1)
    neighbours = bank.neighbours(0, 64)
    check = pairs(rng, val, bank.neighbours(1, 20), 8192)
    model = Aim(a.width).to(a.device)
    optim = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.033)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        optim, a.lr, total_steps=a.steps, pct_start=0.08, div_factor=8, final_div_factor=9
    )
    info = dict(
        basis=bank.stamp,
        width=a.width,
        train=[len(g) for g in groups],
        options={k: v for k, v in vars(a).items() if k != "root"},
    )
    print(info, sum(p.numel() for p in model.parameters()), round(monotonic() - now, 1))
    logs = []
    best = float("inf")
    for step in range(1, a.steps + 1):
        model.train()
        ids = pairs(rng, groups, neighbours, a.batch)
        change, target, goal, move, axis, x = apply(model, bank, ids)
        diff = change - target
        match = (diff.square().sum(2) + 0.4).sqrt().mean(1)
        turns = torch.diff(diff, dim=1).abs().mean((1, 2))
        aim = (goal.square().sum(1) + 0.12).sqrt()
        denom = (move.norm(dim=1) + 9.0) ** 0.55
        loss = ((match + turns * 1.8 + aim * a.aim) / denom).mean()
        optim.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optim.step()
        sched.step()
        pace(a.device)
        if step in (100, a.steps) or step % a.every == 0:
            rows = validate(model, bank, check)
            mean = np.mean(rows, axis=0)
            score = float(mean[-1] + mean[1] * 0.35)
            item = dict(step=step, paired=rows, goal=score)
            logs.append(item)
            print(
                step, *(round(float(v), 3) for v in mean), round(monotonic() - now, 1), flush=True
            )
            if score < best:
                best = score
                save_weights(model, dest)
                (dest / "config.json").write_text(
                    json.dumps(dict(**info, best=item), indent=1) + "\n"
                )
            (dest / "log.json").write_text(json.dumps(logs, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", default="aim")
    p.add_argument("--device", default="cuda")
    p.add_argument("--steps", type=int, default=9000)
    p.add_argument("--batch", type=int, default=512)
    p.add_argument("--width", type=int, default=128)
    p.add_argument("--seed", type=int, default=3307)
    p.add_argument("--lr", type=float, default=0.0018)
    p.add_argument("--aim", type=float, default=0.64)
    p.add_argument("--every", type=int, default=600)
    train(p.parse_args())
