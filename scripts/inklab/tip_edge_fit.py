"""Learn how to read a practice sheet; never select checkpoints on BIZ UD."""

import json
from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import cool
import numpy as np
import torch
from blocks import save_weights, seed_all
from sources import ROOT, hash_of
from tip_edge_loss import Bounds, criterion, marks
from tip_edge_model import Glance
from tip_edge_read import Table


@torch.no_grad()
def assess(table, plan, model, bounds):
    model.eval()
    mem = model.memory(table.bank)
    results = []
    for split in plan:
        total, parent = [], []
        for batch in split:
            field, ids, widths, y = table.batch(batch)
            z = model(field, ids, mem)
            total.append(bounds.validate(field, widths, y, z))
            parent.append(bounds.validate(field, widths, y, field[:, 504:544]))
            cool.pace(table.device)
        summary = torch.stack([torch.stack(v).sum(0) for v in [parent, total]]).cpu().numpy()
        results.append(np.vstack([marks(q) for q in summary]))
    return np.stack(results)


def split_batches(indices, n, seed):
    ids = np.concatenate(indices)
    np.random.default_rng(seed).shuffle(ids)
    return [ids[i : i + n] for i in range(0, len(ids), n)]


def run(o):
    seed_all(o.seed)
    start = monotonic()
    rng = np.random.default_rng(o.seed)
    folder = o.root / "nibs/edge" / o.name
    folder.mkdir(exist_ok=True)
    table = Table(o.root, o.device)
    config = {
        "width": o.width,
        "use_sheet": not o.no_sheet,
        "context": not o.no_photo,
        "optical": o.optical,
    }
    model = Glance(table.m, **config).to(o.device)
    bounds = Bounds(table.m, o.device)
    print(
        "Rows",
        table.count,
        "weights",
        sum(p.numel() for p in model.parameters()),
        "setup",
        round(monotonic() - start, 2),
        flush=True,
    )
    log = {
        "seed": o.seed,
        "steps": o.steps,
        "batch": o.batch,
        "every": o.every,
        "weight": o.weight,
        "model": config,
        "examples": table.count,
        "measures": [
            "arc",
            "H",
            "L",
            "R",
            "hook",
            "rise",
            "left",
            "right",
            "reach",
            "fallingFan",
            "area100",
        ],
        "evaluation": [],
        "inputs": {
            n + s: hash_of(folder.parent / (n + s + ".npz"))
            for n in table.names
            for s in ["", "-control"]
        },
    }
    plan = [split_batches(table.ids[j], min(768, o.batch * 2), o.seed) for j in (1, 2)]
    opt = torch.optim.AdamW(model.parameters(), lr=0.0011, weight_decay=0.025)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=0.0012, total_steps=o.steps, pct_start=0.1, cycle_momentum=False
    )
    best = np.inf
    for step in range(o.steps + 1):
        if step > 0:
            model.train()
            x, ids, width, y = table.batch(table.sample(rng, 0, o.batch))
            opt.zero_grad(set_to_none=True)
            code = model(x, ids, model.memory(table.bank))
            loss, _ = bounds.error(x, width, y, code, o.weight, o.optical)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 0.9, error_if_nonfinite=True)
            opt.step()
            schedule.step()
            cool.pace(o.device)
        if step % o.every and step != o.steps:
            continue
        val = assess(table, plan, model, bounds)
        if not step:
            log["previous"] = val[:, 0].tolist()
            print("parent", np.round(val[:, 0], 3), flush=True)
        q = val[:, 1]
        score = np.array([0.25, 0.75]) @ np.array(list(map(criterion, q)))
        seconds = round(monotonic() - start, 2)
        log["evaluation"].append({"step": step, "time": seconds, "val": q.tolist(), "score": score})
        if step > 0 and score < best:
            best = score
            log["selected"] = step
            save_weights(model, folder)
        print(
            step,
            seconds,
            round(score, 4),
            round(q[0, 0], 4),
            *q[1].round(3),
            log.get("selected"),
            flush=True,
        )
        target = folder / "run.json"
        target.with_suffix(".tmp").write_text(json.dumps(log, allow_nan=False, indent=1) + "\n")
        target.with_suffix(".tmp").replace(target)
    if cool._pacer:
        print("peak junction", cool._pacer.high, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--seed", type=int, default=607)
    p.add_argument("--batch", type=int, default=384)
    p.add_argument("--name", default="glance")
    p.add_argument("--width", type=int, default=112)
    p.add_argument("--optical", action="store_true")
    p.add_argument("--weight", type=float, default=1.0)
    p.add_argument("--steps", type=int, default=5000)
    p.add_argument("--every", type=int, default=250)
    p.add_argument("--no-sheet", action="store_true")
    p.add_argument("--no-photo", action="store_true")
    run(p.parse_args())
