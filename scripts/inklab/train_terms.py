"""Cross-letter prediction of characteristic displacements on a contour."""

from argparse import ArgumentParser
from copy import deepcopy
import json
import math
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from torch import nn

from blocks import seed_all, ema_update, save_weights
from cool import pace
from panel_context import write, read_json
from sources import ROOT, hash_of
from term_data import KANA, DOMAIN, TRAIN, VALID, QUERY, transform

VARIANTS = {
    "arc": ("arc", False, False),
    "linear": ("both", True, True),
    "nib": ("both", True, False),
    "patch": ("patch", True, False),
    "world": ("both", False, False),
}
SCALE = np.array([3.1, 0.78, 0.42, 0.42], np.float32)


def indices(letter, text):
    return np.flatnonzero(np.isin(letter, [KANA.index(c) for c in text]))


def load(root, kind):
    src = root / DOMAIN
    meta = read_json(src / "examples.json")
    assert meta["letters"] == dict(train=TRAIN, validation=VALID, query=QUERY)
    assert meta["archive"] == hash_of(src / "examples.npz")
    with np.load(src / "examples.npz") as f:
        data = dict(f)
    mode, local, linear = VARIANTS[kind]
    train = indices(data["letter"], TRAIN)
    val = indices(data["letter"], VALID)
    tip = data["tip"]
    contexts = {
        "arc": [data["x"]],
        "both": [data["x"], data["patch"]],
        "patch": [data["x"][:, :9], data["patch"]],
    }
    x = np.column_stack([*contexts[mode], data["hole"]])
    x = ((x - x[train].mean(0)) / x[train].std(0).clip(0.12)).clip(-5, 5)
    y = data["y"]
    if local:
        y = transform(y, data["axis"])
    y = y / SCALE[:, None]
    return x.astype(np.float32), y.astype(np.float32), data["mask"], tip, train, val


class Edit(nn.Module):
    def __init__(self, n, d, styles, linear):
        super().__init__()
        if linear:
            self.features = nn.Identity()
        else:
            self.features = nn.Sequential(
                nn.Linear(n, d),
                nn.SiLU(),
                nn.LayerNorm(d),
                nn.Dropout(0.12),
                nn.Linear(d, d),
                nn.SiLU(),
                nn.Dropout(0.08),
            )
        self.out = nn.Linear(n if linear else d, 8 * styles)
        self.styles = styles

    def forward(self, x):
        h = self.features(x)
        return self.out(h).reshape(len(x), self.styles, 4, 2)


def center(x, m):
    return x - (x * m).sum(1, keepdim=True) / m.sum(1, keepdim=True)


def criterion(prob, y, m, tip):
    v = center(prob, m)
    residual = (v - y) * m
    cost = 2.0 * (torch.sqrt(1.0 + residual.square()) - 1.0)
    w = (1.0 + 0.7 * tip) / m.sum(1)
    risk = (cost.sum(1) * w).mean()
    return risk + 0.004 * prob.square().mean()


@torch.inference_mode()
def check(model, examples, val):
    x, y, m, tip = examples
    q = val
    values = []
    for rows in q.split(256):
        values.append(model(x[rows]))
        pace(x.device)
    z = center(torch.cat(values), m[q])
    err = (z - y[q]) * m[q]
    change = (err.square().sum((1, 3)) / m[q].sum(1).view(-1, 1)).cpu().numpy()
    spread = (y[q].square().sum((1, 3)) / m[q].sum(1).view(-1, 1)).cpu().numpy()
    high = tip[q].flatten().cpu().numpy() > 0.5

    def rate(sl):
        return 1.0 - change[sl].sum(0) / spread[sl].sum(0)

    all_values = rate(slice(None))
    tips = rate(high)
    score = (
        all_values @ np.array([0.15, 0.35, 0.25, 0.25]) * 0.67
        + tips @ np.array([0.10, 0.40, 0.25, 0.25]) * 0.33
    )
    return dict(score=float(score), all=all_values.tolist(), tips=tips.tolist())


def train(a):
    dev = a.device
    seed_all(a.seed)
    src = a.root / DOMAIN
    dest = a.out or src / a.kind
    dest.mkdir(exist_ok=True, parents=True)
    state = dest / "state.pt"
    if state.exists() and not a.resume:
        raise ValueError("choose a new experiment or --resume")
    x, y, m, f, train, val = load(a.root, a.kind)
    examples = [torch.tensor(v, device=dev) for v in (x, y, m[:, :, None, None], f[:, None, None])]
    training = torch.tensor(train, device=dev)
    validation = torch.tensor(val, device=dev)
    params = dict(n=x.shape[1], styles=m.shape[1], d=a.width, linear=VARIANTS[a.kind][2])
    net = Edit(**params).to(dev)
    ema = deepcopy(net).eval()
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=0.043)
    meta = dict(
        kind=a.kind,
        variant=list(VARIANTS[a.kind]),
        architecture=params,
        scale=SCALE.tolist(),
        source=hash_of(src / "examples.json"),
        seed=a.seed,
        steps=a.steps,
        lr=a.lr,
        batch=a.batch,
        check=a.check,
        parameters=sum(v.numel() for v in net.parameters()),
    )
    if (dest / "config.json").exists():
        assert read_json(dest / "config.json") == meta
    write(dest / "config.json", meta)
    print(meta, flush=True)
    first, best = 1, -np.inf
    if state.exists():
        data = torch.load(state, map_location=dev, weights_only=True)
        net.load_state_dict(data["net"])
        ema.load_state_dict(data["ema"])
        opt.load_state_dict(data["opt"])
        torch.set_rng_state(data["rng"].cpu())
        if dev == "cuda":
            torch.cuda.set_rng_state(data["gpu"].cpu())
        first = data["step"] + 1
        best = data["best"]
    start = monotonic()
    for step in range(first, a.steps + 1):
        idx = training[torch.randint(len(training), (a.batch,), device=dev)]
        v, b, u, q = [t[idx] for t in examples]
        p = net(v + 0.034 * torch.randn_like(v))
        loss = criterion(p, b, u, q)
        opt.param_groups[0]["lr"] = (
            a.lr * min(1.0, step / 90) * (0.57 + 0.43 * math.cos(math.pi * step / a.steps))
        )
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0)
        opt.step()
        ema_update(ema, net, min(0.986, step / (step + 7)))
        pace(dev)
        if step in [1, 30, 100]:
            print(step, loss.detach().item(), round(monotonic() - start, 1), flush=True)
        if step % a.check == 0 or step == a.steps:
            report = dict(step=step, **check(ema, examples, validation))
            if not math.isfinite(report["score"]):
                raise ValueError("nonfinite validation")
            if report["score"] > best:
                best = report["score"]
                write(dest / "best.json", report)
                save_weights(ema, dest)
            print(
                a.kind,
                step,
                round(report["score"], 4),
                np.round(report["all"], 4),
                np.round(report["tips"], 4),
                round(monotonic() - start, 1),
                flush=True,
            )
            with (dest / "log.jsonl").open("a") as stream:
                print(json.dumps(report), file=stream)
            saved = dict(
                net=net.state_dict(),
                ema=ema.state_dict(),
                opt=opt.state_dict(),
                step=step,
                best=best,
                rng=torch.get_rng_state(),
            )
            if dev == "cuda":
                saved["gpu"] = torch.cuda.get_rng_state()
            torch.save(saved, dest / "next.pt")
            (dest / "next.pt").replace(state)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--kind", choices=list(VARIANTS), default="nib")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--seed", type=int, default=39481)
    p.add_argument("--width", type=int, default=160)
    p.add_argument("--lr", type=float, default=0.0024)
    p.add_argument("--steps", type=int, default=3200)
    p.add_argument("--batch", type=int, default=256)
    p.add_argument("--check", type=int, default=160)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
