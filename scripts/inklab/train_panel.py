"""Ask any set of specimens about a disjoint panel of kana.

Use training-family leave-outs for every gradient step, and the fixed two
development faces to choose when to stop. The two-sided print test (held
out families and real OTFs) is separate from this attribute-space criterion.
"""

from argparse import ArgumentParser
import copy
import json
import math
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from blocks import save_weights, ema_update, seed_all
from cool import pace
from panel_context import Data, PLATES, write
from proof_attention import objective, Panel
from sources import ROOT


def folder(root, key):
    return root / ("panel-" + key)


def label(a):
    if a.pure and a.shared:
        raise ValueError("one ablation at a time")
    return "shared" if a.shared else "pure" if a.pure else "attend"


@torch.inference_mode()
def inspect(data, net):
    summaries = {}
    for key, ref in PLATES.items():
        x, y = data.validation(ref)
        pred = net(*x)
        _, v = objective(pred, y)
        pace(data.dev)
        summaries[key] = dict(
            zip(
                ("loss", "area", "mae", "paired", "shape", "risk", "neighbors"),
                v.tolist(),
                strict=True,
            )
        )
    return dict(means=summaries, score=-float(np.mean([s["risk"] for s in summaries.values()])))


def run(a):
    start = monotonic()
    out = a.out or folder(a.root, label(a))
    out.mkdir(exist_ok=True, parents=True)
    state = out / "state.pt"
    if state.exists() and not a.resume:
        raise ValueError("supply --resume or a new destination")
    seed_all(a.seed)
    data = Data(a.root, a.device)
    rng = np.random.default_rng(a.seed)
    setup = dict(shared=a.shared, pure=a.pure, key=12, width=a.width)
    net = Panel(**setup).to(a.device)
    net.strength.copy_(data.strength)
    model = copy.deepcopy(net).eval().requires_grad_(False)
    settings = dict(
        mode=label(a),
        seed=a.seed,
        steps=a.steps,
        check=a.check,
        lr=a.lr,
        batch=a.batch,
        queries=a.queries,
        model=setup,
        parameters=sum(p.numel() for p in net.parameters()),
        source=data.digest,
    )
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=0.045)
    first, best = 0, -np.inf
    if state.is_file():
        item = torch.load(state, map_location=a.device, weights_only=True)
        if settings != item["config"]:
            raise ValueError("incompatible model")
        net.load_state_dict(item["net"])
        model.load_state_dict(item["avg"])
        opt.load_state_dict(item["optimizer"])
        rng.bit_generator.state = item["rng"]
        first, best = item["step"], item["best"]
        del item
    else:
        write(out / "config.json", settings)
    print(settings, flush=True)
    total = 0.0
    seen = 0
    for j in range(first + 1, a.steps + 1):
        base = a.lr * (0.12 + 0.88 * math.cos(0.5 * math.pi * j / a.steps) ** 2)
        opt.param_groups[0]["lr"] = base * min(1.0, 0.18 + j / 140.0)
        x, y = data.sample(rng, a.batch, a.queries)
        opt.zero_grad(set_to_none=True)
        loss, values = objective(net(*x), y)
        loss.backward()
        grad = torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0)
        opt.step()
        ema_update(model, net, min(0.992, j / (j + 7.0)))
        pace(a.device)
        total = total + values
        seen += 1
        if j in (1, 4, 50) or j % 200 == 0 or j == a.steps:
            numbers = total.cpu().numpy() / seen
            if not np.isfinite(numbers).all() or not math.isfinite(float(grad)):
                raise ValueError("nonfinite")
            print(
                j,
                numbers.round(4),
                round(float(grad), 4),
                round(monotonic() - start, 2),
                flush=True,
            )
            total = 0.0
            seen = 0
        if j % a.check == 0 or j == a.steps:
            info = inspect(data, model)
            info["step"] = j
            if info["score"] > best:
                best = info["score"]
                save_weights(model, out)
                write(out / "best.json", info)
            print(
                "val",
                j,
                round(info["score"], 6),
                round(best, 6),
                [round(v["area"], 3) for v in info["means"].values()],
                flush=True,
            )
            with (out / "record.jsonl").open("a") as f:
                print(json.dumps(info), file=f)
            torch.save(
                dict(
                    config=settings,
                    net=net.state_dict(),
                    avg=model.state_dict(),
                    optimizer=opt.state_dict(),
                    step=j,
                    best=best,
                    rng=rng.bit_generator.state,
                ),
                state.with_suffix(".tmp"),
            )
            state.with_suffix(".tmp").replace(state)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--seed", type=int, default=50051)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--lr", type=float, default=0.002)
    p.add_argument("--batch", type=int, default=14)
    p.add_argument("--queries", type=int, default=12)
    p.add_argument("--steps", type=int, default=8400)
    p.add_argument("--check", type=int, default=300)
    p.add_argument("--width", type=int, default=40)
    p.add_argument("--pure", action="store_true", help="use the style mixture alone")
    p.add_argument("--shared", action="store_true", help="ask every target the same question")
    p.add_argument("--resume", action="store_true")
    run(p.parse_args())
