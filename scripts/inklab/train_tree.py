"""Learn how to put symbols in context and back into isolation."""

import argparse
import copy
import json
import math
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from blocks import ema_update, save_weights, seed_all
from cool import pace
from sources import ROOT
from tree_inputs import Tables
from tree_model import Grammar, warp_grids, measure, ink
from tree_plan import Algebra, Work, compile_set


class Validation:
    def __init__(self, root, table, limit):
        engine = Algebra(root, table)
        self.device = table.device
        rows = table.book.rows["val"]
        truth = table.book.ink("val")
        rng = np.random.default_rng(2218405)
        self.work = {}
        # Separate simple and scarce contexts. Hold out even the entire
        # compound when inferring a glyph from its other appearances.
        single = set(compile_set(engine, rows, "same")[0])
        known = set(compile_set(engine, rows, "peers")[0])
        for mode in ("tree", "inverse"):
            ix, plans, _ = compile_set(engine, rows, mode)
            masks = (
                {"inverse": np.ones(len(ix), bool)}
                if mode == "inverse"
                else dict(
                    direct=np.array([i in single for i in ix]),
                    transfer=np.array([i in known - single for i in ix]),
                    compose=np.array([i not in known for i in ix]),
                )
            )
            for name, mask in masks.items():
                selected = rng.permutation(np.flatnonzero(mask))[:limit]
                flow = Work(table, [plans[j] for j in selected])
                y = torch.as_tensor(np.array(truth[ix[selected]]), device=table.device)
                self.work[name] = flow, y
        print("validation", [(name, len(d[1])) for name, d in self.work.items()], flush=True)

    @torch.inference_mode()
    def __call__(self, net, grids, batch):
        stats = {}
        for name, (work, y) in self.work.items():
            outs = work.run(net, grids, batch)
            result = outs[work.index]
            rows = []
            for j in range(0, len(y), batch):
                p = result[j : j + batch]
                t = y[j : j + batch]
                a = p >= 0
                b = t[..., 0] >= 128
                iou = (a & b).sum((2, 3)) / (a | b).sum((2, 3)).clamp_min(1)
                area = abs(ink(p).mean((2, 3)) - t[..., 0].float().mean((2, 3)) / 255.0)
                rows.append(torch.cat([iou, area], 1))
                pace(self.device)
            v = torch.cat(rows).mean(0).cpu().tolist()
            stats[name] = dict(
                n=len(y),
                iou=0.5 * (v[0] + v[1]),
                gothic=v[0],
                mincho=v[1],
                area=0.5 * (v[2] + v[3]),
            )
        criterion = sum(
            w * (stats[name]["iou"] - 0.95 * stats[name]["area"])
            for name, w in zip(
                ("direct", "transfer", "compose", "inverse"), (0.46, 0.29, 0.11, 0.14), strict=True
            )
        )
        return criterion, stats


def train(
    root, out, d, batch, steps, check, seed, device, lr, validation, resume, decoder, criterion
):
    seed_all(seed)
    bank = Tables(root, device, True)
    valid = Validation(root, bank, validation)
    folder = out or root / "tree"
    folder.mkdir(exist_ok=True, parents=True)
    net = Grammar(d, decoder)
    cases = list(bank.reg.layouts)
    net.bounds.copy_(torch.tensor(bank.bounds))
    grid = warp_grids(net.bounds).to(device)
    net = net.to(device)
    ema = copy.deepcopy(net).requires_grad_(False).eval()
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=0.012, betas=(0.9, 0.985))
    info = dict(
        d=d,
        decoder=decoder,
        loss=criterion,
        batch=batch,
        steps=steps,
        check=check,
        seed=seed,
        lr=lr,
        validation=validation,
        operators=cases,
        parameters=sum(p.numel() for p in net.parameters()),
        compose=len(bank.usable),
        inverse=len(bank.lift),
        effects=bank.version,
    )
    print(info, flush=True)
    state = folder / "resume.pt"
    best = -1.0e8
    start = 0
    hist = []
    if resume and state.exists():
        prev = torch.load(state, map_location="cpu", weights_only=True)
        if info != prev["info"]:
            raise ValueError("incompatible training run")
        net.load_state_dict(prev["net"])
        opt.load_state_dict(prev["opt"])
        ema.load_state_dict(prev["ema"])
        torch.set_rng_state(prev["rng"])
        if device == "cuda":
            torch.cuda.set_rng_state(prev["gpu"])
        start = prev["step"]
        hist = prev["history"]
        best = prev["best"]
        del prev
    t = monotonic()
    running = []
    for i in range(start + 1, steps + 1):
        x, y = bank.training_batch(batch)
        pred = net(*x, grid)
        score = measure(pred, y, criterion)
        rate = lr * min(1.0, i / 520.0) * (0.068 + 0.932 * math.cos(i / steps * math.pi * 0.5) ** 2)
        for param in opt.param_groups:
            param["lr"] = rate
        opt.zero_grad(set_to_none=True)
        score.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        ema_update(ema, net, min(0.994, i / (i + 1)))
        pace(device)
        running.append(float(score.detach()))
        if i in (1, steps) or i % 160 == 0:
            value = float(np.mean(running))
            mem = round(torch.cuda.max_memory_allocated() / 2**30, 3) if device == "cuda" else 0
            print(
                i,
                "loss",
                round(value, 6),
                "GB",
                mem,
                "elapsed",
                round(monotonic() - t, 1),
                flush=True,
            )
            if not np.isfinite(value):
                raise ValueError("loss diverged")
            running = []
        if i % check == 0 or i == steps:
            rank, stats = valid(ema, grid, batch)
            hist.append(dict(step=i, criterion=rank, **stats))
            (folder / "history.json").write_text(json.dumps(hist, indent=1) + "\n")
            print(
                "validation",
                i,
                round(rank, 6),
                {k: round(m["iou"], 5) for k, m in stats.items()},
                flush=True,
            )
            if rank > best:
                best = rank
                save_weights(ema, folder)
                config = info | dict(selected=i, criterion=rank, metrics=stats)
                (folder / "config.json").write_text(
                    json.dumps(config, indent=1, ensure_ascii=False) + "\n"
                )
            tmp = folder / "state.tmp"
            torch.save(
                dict(
                    info=info,
                    step=i,
                    best=best,
                    history=hist,
                    net=net.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                    rng=torch.get_rng_state(),
                    gpu=torch.cuda.get_rng_state() if device == "cuda" else None,
                ),
                tmp,
            )
            tmp.replace(state)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--d", type=int, default=56)
    p.add_argument("--device", choices=["cuda", "cpu"], default="cpu")
    p.add_argument("--criterion", choices=["raw", "local"], default="local")
    p.add_argument("--decoder", choices=["smooth", "block", "shared"], default="shared")
    p.add_argument("--steps", type=int, default=57600)
    p.add_argument("--batch", type=int, default=22)
    p.add_argument("--seed", type=int, default=715202)
    p.add_argument("--check", type=int, default=960)
    p.add_argument("--lr", type=float, default=0.00068)
    p.add_argument("--validation", type=int, default=160)
    p.add_argument("--resume", action="store_true")
    train(**vars(p.parse_args()))
