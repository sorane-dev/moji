"""Learn selection, mixtures and conditional generation of terminal contours."""

from argparse import ArgumentParser
from copy import deepcopy
from pathlib import Path
import json
import math
from time import monotonic

import numpy as np
import torch

from blocks import seed_all, save_weights, ema_update
from cap_task import Tasks, DEVREF, VALID, FOLDER
from cap_net import Terminals, KINDS, criterion
from cool import pace
from panel_context import write, read_json
from sources import ROOT, hash_of


def batch(examples, table):
    q, k, m, t = examples
    n = q.size
    keys = np.concatenate([q.ravel(), k.ravel(), t.ravel()])
    # Restrict the input table to examples of this episode. The last
    # block contains supervision only and is not addressable by queries.
    cols = torch.as_tensor(keys, dtype=torch.long, device=table.device)
    a = torch.arange(n, device=table.device).view(q.shape)
    b = torch.arange(n, n + k.size, device=table.device).view(k.shape)
    return table[cols], a, b, torch.as_tensor(m, device=table.device), a + (n + k.size)


@torch.inference_mode()
def check(net, v):
    # Evaluate the 40 small jobs on CPU as a single-threaded batch.
    h = deepcopy(net).to("cpu").eval()
    output = []
    for x, q, k, m, t in v:
        y, a, b = h(x[: int(k.max()) + 1], q, k, m)
        src = x[q][:, :, 22:]
        target = x[t][:, :, 22:]
        diff = y - target
        loss = (diff**2).mean(2)
        base = ((src - target) ** 2).mean(2)
        rating = torch.maximum(b.squeeze(-1), a.amax(2))
        output.append(torch.stack([loss, base, b.squeeze(-1), rating], 2).flatten(0, 1))
    y = torch.cat(output).numpy()
    return dict(
        score=float(1.0 - y[:, 0].mean() / y[:, 1].mean()),
        loss=float(y[:, 0].mean()),
        cases=len(y),
        keep=float(y[:, 2].mean()),
        peak=float(y[:, 3].mean()),
    )


def train(a):
    seed_all(a.seed)
    torch.set_num_threads(1)
    dev = a.device
    tasks = Tasks(a.root)
    dis = torch.from_numpy(tasks.x)
    val = [batch(v, dis) for v in tasks.evaluate(VALID, DEVREF, 192)]
    table = dis.to(dev)
    path = a.out or a.root / FOLDER / a.kind
    path.mkdir(exist_ok=True, parents=True)
    state = path / "state.pt"
    if state.exists() and not a.resume:
        raise ValueError("new name or --resume")
    generator = np.random.default_rng(a.seed + 1)
    params = dict(kind=a.kind, d=a.width, h=a.dim)
    net = Terminals(**params).to(dev)
    ema = deepcopy(net).eval()
    opt = torch.optim.AdamW(net.parameters(), weight_decay=0.034, lr=a.lr)
    cfg = dict(
        source=tasks.sha,
        steps=a.steps,
        lr=a.lr,
        params=params,
        model=hash_of(Path(__file__).with_name("cap_net.py")),
        seed=a.seed,
        batch=a.faces,
        queries=a.queries,
        validation=DEVREF,
        check=a.check,
        parameters=sum(v.numel() for v in net.parameters()),
    )
    if (path / "config.json").exists():
        assert read_json(path / "config.json") == cfg
    print(cfg, flush=True)
    write(path / "config.json", cfg)
    first, best = 1, -math.inf
    if state.exists():
        data = torch.load(state, map_location=dev, weights_only=True)
        net.load_state_dict(data["net"])
        ema.load_state_dict(data["ema"])
        opt.load_state_dict(data["opt"])
        generator.bit_generator.state = data["rng"]
        first = data["step"] + 1
        best = data["best"]
    start = monotonic()
    for step in range(first, a.steps + 1):
        draw = tasks.episodes(generator, a.faces, a.queries)
        x, q, k, m, t = batch(draw, table)
        out = net(x[: -t.numel()], q, k, m)
        loss = criterion(out, q, k, t, x, a.kind)
        opt.param_groups[0]["lr"] = (
            a.lr * min(1.0, step / 90) * (0.57 + 0.43 * math.cos(math.pi * step / a.steps))
        )
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        ema_update(ema, net, min(0.988, step / (step + 9)))
        pace(dev)
        if step in (1, 50, 100):
            print(step, loss.item(), round(monotonic() - start, 1), flush=True)
        if step % a.check == 0 or step == a.steps:
            summary = dict(step=step, **check(ema, val))
            if not np.isfinite(summary["score"]):
                raise ArithmeticError("loss")
            if summary["score"] > best:
                best = summary["score"]
                write(path / "best.json", summary)
                save_weights(ema, path)
            print(
                a.kind,
                step,
                np.round([summary[k] for k in ["score", "loss", "keep", "peak"]], 4),
                round(monotonic() - start, 1),
                flush=True,
            )
            with (path / "log.jsonl").open("a") as f:
                print(json.dumps(summary), file=f)
            torch.save(
                dict(
                    net=net.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                    step=step,
                    best=best,
                    rng=generator.bit_generator.state,
                ),
                path / "tmp.pt",
            )
            (path / "tmp.pt").replace(state)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--kind", choices=KINDS, default="plain")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--seed", type=int, default=55913)
    p.add_argument("--width", type=int, default=96)
    p.add_argument("--dim", type=int, default=32)
    p.add_argument("--lr", type=float, default=0.0025)
    p.add_argument("--steps", type=int, default=5200)
    p.add_argument("--faces", type=int, default=8)
    p.add_argument("--queries", type=int, default=24)
    p.add_argument("--check", type=int, default=260)
    train(p.parse_args())
