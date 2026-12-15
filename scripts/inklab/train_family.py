"""Train on new fonts given a set of examples. Select on composed letters."""

from argparse import ArgumentParser
import copy
import json
import math
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from blocks import ema_update, save_weights, seed_all
from cool import pace
from family_data import Train, Validate
from family_model import Laws, Fit, loss
from sources import ROOT


def write(path, obj):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, allow_nan=False) + "\n")
    tmp.replace(path)


def summary(data):
    row = {k: float(np.mean([f[k] for f in data.values()])) for k in ("iou", "tone", "gap")}
    # All six validation cuts count once regardless of coverage.
    row["score"] = row["iou"] - 0.007 * row["tone"] - 0.12 * row["gap"]
    return row


def train(a):
    start = monotonic()
    seed_all(a.seed)
    out = a.out or a.root / ("family-blind" if a.blind else "family")
    out.mkdir(exist_ok=True, parents=True)
    resume = out / "state.pt"
    if not a.resume and resume.exists():
        raise ValueError("use --resume or a separate folder")
    rng = np.random.default_rng(a.seed)
    model = dict(d=a.d, width=a.width, layers=a.layers, blind=a.blind)
    setup = dict(ridge=a.ridge, quad=a.quad, steps=a.fit, radius=a.radius)
    law = Laws(**model).to(a.device)
    teacher = copy.deepcopy(law).requires_grad_(False)
    solver = Fit(**setup).to(a.device)
    optimizer = torch.optim.AdamW(law.parameters(), lr=a.lr, weight_decay=0.015)
    data = Train(a.root, a.device, a.limit)
    check = Validate(a.root, a.valid)
    cfg = dict(
        model=model,
        fit=setup,
        train=data.names,
        aliases=data.aliases,
        chars=data.chars,
        sha=data.hashes,
        valid=a.valid,
        parameters=sum(v.numel() for v in law.parameters()),
        steps=a.steps,
        seed=a.seed,
        lr=a.lr,
        size=a.batch,
        refs=a.refs,
        cuts=a.cuts,
        check=a.check,
        darkness=a.darkness,
        stiffness=a.stiffness,
    )
    print(
        len(data.names),
        "fonts",
        data.aliases,
        len(data.chars),
        cfg["parameters"],
        "parameters",
        round(monotonic() - start, 2),
        flush=True,
    )
    first, best = 0, -1.0
    if resume.exists():
        snap = torch.load(resume, map_location=a.device, weights_only=True)
        if cfg != snap["config"]:
            raise ValueError("configuration, data or inputs changed")
        first, best = snap["step"], snap["best"]
        law.load_state_dict(snap["model"])
        teacher.load_state_dict(snap["shadow"])
        optimizer.load_state_dict(snap["optimizer"])
        rng.bit_generator.state = snap["numpy"]
        del snap
    else:
        write(out / "config.json", cfg)
        simple = check.evaluate(teacher, solver, True)
        row = summary(simple)
        write(out / "affine.json", dict(per_face=simple, **row))
        print("six explicit modes", row, flush=True)
    monitor, seen = 0.0, 0
    for step in range(first + 1, a.steps + 1):
        geo, src, target, area = data.sample(rng, a.batch, a.cuts, a.refs)
        rate = min(1.0, step / 480 + 0.15) * (
            0.11 + 0.89 * math.cos(step * math.pi / (2 * a.steps)) ** 2
        )
        for group in optimizer.param_groups:
            group["lr"] = a.lr * rate
        optimizer.zero_grad(set_to_none=True)
        n = a.refs
        planes = law(*geo)
        coef = solver(tuple(v[:n] for v in geo), planes[:n], src[:n], target[:, :n])
        temp = 0.50 + 0.9 * max(0.0, 1.0 - step / (0.7 * a.steps)) ** 2
        objective, dist = loss(
            solver.quad,
            tuple(v[n:] for v in geo),
            planes[n:],
            coef,
            src[n:],
            target[:, n:],
            area[:, n:],
            temp,
            a.stiffness,
            a.darkness,
        )
        objective.backward()
        norm = torch.nn.utils.clip_grad_norm_(law.parameters(), 1.0)
        optimizer.step()
        ema_update(teacher, law, min(0.993, step / (step + 16)))
        monitor = monitor + dist.detach()
        seen += 1
        pace(a.device)
        if step in (1, 10, 50) or step % 250 == 0 or step == a.steps:
            v = float(monitor) / seen
            if not math.isfinite(v) or not math.isfinite(float(norm)):
                raise FloatingPointError("non-finite motion")
            mem = round(torch.cuda.max_memory_allocated() / 2**20) if a.device == "cuda" else 0
            print(
                step,
                round(v, 4),
                round(float(norm), 4),
                mem,
                round(monotonic() - start, 1),
                flush=True,
            )
            monitor, seen = 0.0, 0
        if step % a.check == 0 or step == a.steps:
            metrics = check.evaluate(teacher, solver)
            entry = dict(step=step, **summary(metrics), per_face=metrics)
            with (out / "history.jsonl").open("a") as f:
                f.write(json.dumps(entry, allow_nan=False) + "\n")
            if entry["score"] > best:
                best = entry["score"]
                save_weights(teacher, out)
                write(out / "best.json", entry)
            print(
                "val",
                step,
                {k: round(v, 5) for k, v in entry.items() if k != "per_face"},
                "best",
                round(best, 5),
                flush=True,
            )
            torch.save(
                dict(
                    config=cfg,
                    step=step,
                    best=best,
                    model=law.state_dict(),
                    shadow=teacher.state_dict(),
                    optimizer=optimizer.state_dict(),
                    numpy=rng.bit_generator.state,
                ),
                resume.with_suffix(".tmp"),
            )
            resume.with_suffix(".tmp").replace(resume)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--seed", type=int, default=562311)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--blind", action="store_true")
    p.add_argument("--d", type=int, default=80)
    p.add_argument("--width", type=int, default=24)
    p.add_argument("--layers", type=int, default=3)
    p.add_argument("--lr", type=float, default=0.00086)
    p.add_argument("--darkness", type=float, default=0.24)
    p.add_argument("--stiffness", type=float, default=0.046)
    p.add_argument("--steps", type=int, default=21600)
    p.add_argument("--check", type=int, default=900)
    p.add_argument("--valid", type=int, default=104)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--refs", type=int, default=12)
    p.add_argument("--batch", type=int, default=20)
    p.add_argument("--cuts", type=int, default=4)
    p.add_argument("--quad", type=int, default=5)
    p.add_argument("--fit", type=int, default=3)
    p.add_argument("--radius", type=float, default=0.84)
    p.add_argument("--ridge", type=float, default=0.011)
    train(p.parse_args())
