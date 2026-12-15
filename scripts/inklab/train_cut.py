"""Fit changes in true static cuts via a boundary shape derivative."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json
import math
import copy

import numpy as np
import torch

from blocks import ema_update, seed_all, save_weights
from cool import pace
from cut_model import Pressure, regularity
from cut_gradient import Boundary
from cut_samples import Samples, check
from sources import ROOT


def train(a):
    seed_all(a.seed)
    started = monotonic()
    data = Samples(a.root, a.device, a.limit, a.valid)
    rng = np.random.default_rng(a.seed)
    path = a.out or a.root / ("cut-plain" if a.plain else "cut-model")
    path.mkdir(parents=True, exist_ok=True)
    options = dict(d=a.width, layers=a.layers, plain=a.plain)
    boundary = Boundary(a.quad).to(a.device)
    model = Pressure(**options).to(a.device)
    shadow = copy.deepcopy(model).requires_grad_(False).eval()
    opt = torch.optim.AdamW(
        model.parameters(), lr=a.lr, betas=(0.9, 0.97), weight_decay=0.023, foreach=True
    )
    cfg = dict(
        seed=a.seed,
        structure=options,
        batch=a.batch,
        limit=a.limit,
        check=a.check,
        parameters=sum(v.numel() for v in model.parameters()),
        sources=data.provenance,
        pairs=data.pairs,
        valid=a.valid,
        quad=a.quad,
        regularize=a.regularize,
        visibility=a.visible,
        steps=a.steps,
        lr=a.lr,
        device=a.device,
    )
    print(cfg, round(monotonic() - started, 2), flush=True)
    best = -1.0
    start = 0
    state = path / "state.pt"
    if a.resume and state.exists():
        info = torch.load(state, map_location=a.device, weights_only=False)
        assert cfg == info["config"]
        start, best = info["step"], info["best"]
        model.load_state_dict(info["net"])
        shadow.load_state_dict(info["ema"])
        opt.load_state_dict(info["opt"])
        rng.bit_generator.state = info["numpy"]
        torch.set_rng_state(info["cpu"].cpu())
        if a.device == "cuda":
            torch.cuda.set_rng_state(info["gpu"].cpu())
        del info
    elif state.exists():
        raise ValueError("use --resume or a different --out")
    else:
        (path / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    loss_sum = 0.0
    seen = 0
    for step in range(start + 1, a.steps + 1):
        args, source, target = data.sample(rng, a.batch)
        for g in opt.param_groups:
            g["lr"] = (
                a.lr
                * min(1.0, 0.12 + step / 400)
                * (0.15 + 0.85 * math.cos(step * math.pi * 0.5 / a.steps) ** 2)
            )
        opt.zero_grad(set_to_none=True)
        delta = model(*args)
        x, geo, adj, mask, view, base, condition, script = args
        width = 0.52 + 0.92 * (1 - min(1.0, step / (a.steps * 0.68))) ** 2
        gradient, dist = boundary(
            x + delta, geo, adj, mask, target, width, (x, source) if a.visible else None
        )
        reg = regularity(delta, x, geo, adj, mask, base, condition)
        (gradient + a.regularize * reg).mean().backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.5)
        opt.step()
        ema_update(shadow, model, min(0.992, step / (step + 14)))
        loss_sum = loss_sum + dist.mean()
        seen += 1
        if a.device == "cuda":
            pace(a.device)
        if step in (1, 8, 50, 100) or step % 200 == 0 or step == a.steps:
            x = float(loss_sum) / seen
            if not math.isfinite(x):
                raise RuntimeError("nonfinite boundary distance")
            print(step, round(x, 5), round(monotonic() - started, 2), flush=True)
            loss_sum, seen = 0.0, 0
        if step % a.check == 0 or step == a.steps:
            report = check(shadow, data, a.batch)
            report.update(
                step=step,
                peak_mib=torch.cuda.max_memory_allocated() // 2**20 if a.device == "cuda" else 0,
            )
            print(report, flush=True)
            with (path / "history.jsonl").open("a") as file:
                file.write(json.dumps(report) + "\n")
            if report["score"] > best:
                save_weights(shadow, path)
                best = report["score"]
                (path / "best.json").write_text(json.dumps(report, indent=1) + "\n")
            if a.resume:
                torch.save(
                    dict(
                        config=cfg,
                        step=step,
                        net=model.state_dict(),
                        ema=shadow.state_dict(),
                        opt=opt.state_dict(),
                        best=best,
                        numpy=rng.bit_generator.state,
                        cpu=torch.get_rng_state(),
                        gpu=torch.cuda.get_rng_state() if a.device == "cuda" else None,
                    ),
                    path / "partial.pt",
                )
                (path / "partial.pt").replace(state)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--out", type=Path)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--visible", action="store_true")
    p.add_argument("--quad", type=int, default=8)
    p.add_argument("--valid", type=int, default=72)
    p.add_argument("--regularize", type=float, default=0.045)
    p.add_argument("--plain", action="store_true", help="mask the optical profile as an ablation")
    p.add_argument("--lr", type=float, default=0.0010)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--seed", type=int, default=77219)
    p.add_argument("--check", type=int, default=1000)
    p.add_argument("--steps", type=int, default=30000)
    p.add_argument("--width", type=int, default=64)
    p.add_argument("--layers", type=int, default=3)
    p.add_argument("--resume", action="store_true")
    a = p.parse_args()
    if a.limit and not a.out:
        p.error("provide --out with --limit")
    train(a)
