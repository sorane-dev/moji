"""Restore an isolated design from a component compressed into another body."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json
import math
import copy

import numpy as np
import torch

from blocks import ema_update, save_weights, seed_all
from cool import pace
from cut_gradient import Boundary
from solo_model import Solo, criterion
from solo_tasks import Study
from sources import ROOT


def train(a):
    out = a.out or a.root / ("solo-guard" if a.guard else "solo")
    out.mkdir(exist_ok=True, parents=True)
    name = out / "state.pt"
    if name.is_file() and not a.resume:
        raise ValueError("use --resume or another folder")
    start = monotonic()
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    cases = Study(a.root, a.device)
    cfg = dict(
        model=dict(d=a.d, layers=a.layers),
        steps=a.steps,
        batch=a.batch,
        seed=a.seed,
        lr=a.lr,
        hidden=a.hidden,
        quad=a.quad,
        projection=a.projection,
        check=a.check,
        limit=a.valid,
        sources=cases.sources,
    )
    if a.max_step is not None:
        if not (0 < a.max_step <= 32 and a.out):
            raise ValueError("supply --out and a positive --max-step up to 32")
        cfg["model"].update(limit=a.max_step)
    if a.guard:
        from solo_constraints import Contacts

        cfg["model"].setdefault("limit", 10.0)
        for sample in cases.train:
            sample.rays = Contacts(a.root, sample)
        cfg["rays"] = [s.rays.entry for s in cases.train]
    model = Solo(**cfg["model"]).to(a.device)
    quad = Boundary(a.quad).to(a.device)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.012)
    net = copy.deepcopy(model).eval().requires_grad_(False)
    cfg["weights"] = sum(v.numel() for v in model.parameters())
    first, best = 0, -1.0
    if name.is_file():
        row = torch.load(name, map_location=a.device, weights_only=True)
        if row["cfg"] != cfg:
            raise ValueError("different sources or training options")
        first, best = row["step"], row["best"]
        model.load_state_dict(row["model"])
        net.load_state_dict(row["shadow"])
        opt.load_state_dict(row["opt"])
        rng.bit_generator.state = row["state"]
        del row
    else:
        (out / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    total, seen = 0.0, 0
    for step in range(first + 1, a.steps + 1):
        factor = min(1.0, 0.15 + step / 380) * (
            0.09 + 0.91 * math.cos(0.5 * math.pi * step / a.steps) ** 2
        )
        for group in opt.param_groups:
            group["lr"] = a.lr * factor
        sample = cases.train[int(rng.integers(len(cases.train)))]
        inputs, target = sample.training(rng, a.batch, a.hidden)
        opt.zero_grad(set_to_none=True)
        src = model(*inputs)
        f = step / a.steps
        width = 0.58 + 1.1 * max(0.0, 1.0 - f / 0.72) ** 2
        value, metrics = criterion(
            src,
            inputs,
            *target[:2],
            quad,
            width,
            a.projection * (1.4 - 0.7 * min(1.0, f / 0.7)),
            target[2] if a.guard else None,
        )
        value.backward()
        grad = torch.nn.utils.clip_grad_norm_(model.parameters(), 1.5)
        opt.step()
        ema_update(net, model, min(0.992, step / (step + 12)))
        total = total + metrics
        seen += 1
        pace(a.device)
        if step in (1, 10, 40, 100) or step % 250 == 0 or step == a.steps:
            v = (total / seen).cpu().numpy()
            if not np.isfinite(v).all() or not math.isfinite(float(grad)):
                raise ArithmeticError("nonfinite moving outline")
            high = torch.cuda.max_memory_allocated() / 2**20 if a.device == "cuda" else 0.0
            print(
                step,
                np.round(v, 4),
                round(float(grad), 3),
                int(high),
                round(monotonic() - start, 1),
                flush=True,
            )
            total, seen = 0.0, 0
        if step % a.check == 0 or step == a.steps:
            row = cases.validate(net, a.valid)
            row.update(step=step)
            with (out / "history.jsonl").open("a") as f:
                f.write(json.dumps(row, allow_nan=False) + "\n")
            if row["score"] > best:
                best = row["score"]
                save_weights(net, out)
                (out / "best.json").write_text(json.dumps(row, indent=1, allow_nan=False) + "\n")
            print(
                "val",
                step,
                *(round(row[k], 5) for k in ["iou", "gap", "area", "score"]),
                "best",
                round(best, 5),
                flush=True,
            )
            torch.save(
                dict(
                    cfg=cfg,
                    step=step,
                    best=best,
                    state=rng.bit_generator.state,
                    model=model.state_dict(),
                    opt=opt.state_dict(),
                    shadow=net.state_dict(),
                ),
                name.with_suffix(".tmp"),
            )
            name.with_suffix(".tmp").replace(name)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--guard", action="store_true")
    p.add_argument(
        "--max-step", type=float, help="override the default per-axis limit for a matched ablation"
    )
    p.add_argument("--seed", type=int, default=720337)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--d", type=int, default=96)
    p.add_argument("--layers", type=int, default=3)
    p.add_argument("--lr", type=float, default=0.00071)
    p.add_argument("--hidden", type=float, default=0.34)
    p.add_argument("--projection", type=float, default=0.19)
    p.add_argument("--batch", type=int, default=40)
    p.add_argument("--steps", type=int, default=21600)
    p.add_argument("--check", type=int, default=900)
    p.add_argument("--valid", type=int, default=112)
    p.add_argument("--quad", type=int, default=7)
    train(p.parse_args())
