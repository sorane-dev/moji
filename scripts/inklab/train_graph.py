"""Whole-glyph graph optimization on rounded Regular outlines only."""

import argparse
import copy
import json
from pathlib import Path
import time

import numpy as np
import torch
from torch.nn import functional as F

from graph_net import OutlineGraph, tensors
from blocks import seed_all, ema_update, save_weights
from outline_net import normalize, SCALE
from outline_data import FAMILIES
from train_outline import regress
from sources import ROOT


def raw(root, face, split):
    folder = FAMILIES[face]
    with (
        np.load(root / "outline" / folder / (split + ".npz")) as data,
        np.load(root / "graph" / folder / (split + ".npz")) as geo,
    ):
        p = data["p"]
        label = (p[:, 1:] - np.rint(p[:, :1])).reshape(-1, 6)
        return (
            geo["f"].astype("float32"),
            geo["b"],
            geo["idx"],
            geo["edge"],
            data["ends"],
            data["offset"],
            label,
        )


def encode(data, face, stats):
    f, b, idx, edges, ends, offset, y = data
    x = normalize(f, face, stats["mu"], stats["sd"])
    return x, idx, edges, ends, offset, (y - b @ stats["reg"][face]) / SCALE


def training(root, folder):
    train = [raw(root, i, "train") for i in range(len(FAMILIES))]
    mu = np.mean([t[0].mean(0, dtype="float64") for t in train], 0).astype("float32")
    sd = np.sqrt(np.mean([np.mean((t[0] - mu) ** 2, 0, dtype="float64") for t in train], 0)).clip(
        0.015, None
    )
    reg = np.stack([regress(t[1], t[-1]) for t in train])
    stats = dict(mu=mu, sd=sd.astype("float32"), reg=reg)
    np.savez(folder / "stats.npz", **stats)
    return [encode(v, i, stats) for i, v in enumerate(train)], [
        encode(raw(root, i, "val"), i, stats) for i in range(len(FAMILIES))
    ]


def assemble(train, kinds, rng):
    pieces = []
    offset = 0
    for i in kinds:
        x, idx, edge, ends, of, y = train[i]
        k = rng.integers(len(of) - 1)
        a, b = of[k : k + 2]
        last = np.zeros(b - a, bool)
        last[-1] = True
        pieces.append((x[a:b], edge[a:b], idx[a:b] + np.int32(offset - a), ends[a:b], last, y[a:b]))
        offset += b - a
    *data, y = [np.concatenate(t) for t in zip(*pieces)]
    return tensors(*data), torch.from_numpy(y)


@torch.inference_mode()
def validate(net, data):
    errors = []
    for x, idx, edge, ends, of, y in data:
        last = np.zeros_like(ends)
        last[of[1:] - 1] = True
        score = 0.0
        for j in range(0, len(of) - 1, 45):
            a, b = of[j], of[min(j + 45, len(of) - 1)]
            output = net(*tensors(x[a:b], edge[a:b], idx[a:b] - a, ends[a:b], last[a:b])).numpy()
            score += float(np.abs(output - y[a:b]).sum())
        errors.append(score / y.size)
    return errors


def graph_loss(pred, truth, data):
    _, edge, (_, nxt), idx, _ = data
    err = pred - truth
    point = F.smooth_l1_loss(pred, truth, beta=0.12)
    step = F.smooth_l1_loss(err, err[nxt], beta=0.10)
    # Encourage consistent motion across short strokes and gaps, using the same
    # static edge interpolation for the predicted and teacher displacements.
    ix = idx[:, :2]
    opp = torch.lerp(err[ix], err[nxt[ix]], edge[:, :2, 4:5])
    focus = edge[:, :2, 10:11] * (0.35 + 0.65 * edge[:, :2, 2:3])
    delta = opp - err[:, None]
    across = (
        focus * F.smooth_l1_loss(delta, torch.zeros_like(delta), reduction="none", beta=0.14)
    ).mean()
    return point + 0.34 * step + 0.3 * across


def train(a):
    start = time.time()
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    folder = a.root / "graph-model"
    folder.mkdir(exist_ok=True, parents=True)
    data, val = training(a.root, folder)
    net = OutlineGraph(a.width, a.depth)
    ema = copy.deepcopy(net).requires_grad_(False).eval()
    opt = torch.optim.AdamW(
        net.parameters(), lr=a.lr, betas=(0.9, 0.976), weight_decay=0.025, foreach=True
    )
    cfg = dict(
        width=a.width,
        depth=a.depth,
        seed=a.seed,
        params=sum(p.numel() for p in net.parameters()),
        counts=[len(x[0]) for x in data],
        steps=a.steps,
        lr=a.lr,
        batch=a.batch,
        inputs="integer regular",
    )
    print(cfg, "preparation", round(time.time() - start, 2))
    offset = 0
    best = 1.0e5
    if a.resume:
        state = torch.load(folder / "resume.pt", map_location="cpu", weights_only=True)
        assert state["config"] == cfg
        net.load_state_dict(state["net"])
        ema.load_state_dict(state["ema"])
        opt.load_state_dict(state["opt"])
        offset = state["step"]
        best = state["best"]
        rng.bit_generator.state = state["rng"]
        torch.set_rng_state(state["torch"])
    (folder / "config.json").write_text(json.dumps(cfg, indent=1))
    running = 0.0
    n = 0
    t = time.time()
    for step in range(offset + 1, a.steps + 1):
        kinds = rng.choice(len(data), a.batch, p=[0.234, 0.208, 0.22, 0.11, 0.228])
        batch, y = assemble(data, kinds, rng)
        pred = net(*batch)
        loss = graph_loss(pred, y, batch)
        lr = float(
            a.lr * min(1.0, step / 520) * (0.055 + 0.945 * np.cos(step / a.steps * np.pi / 2) ** 2)
        )
        for g in opt.param_groups:
            g["lr"] = lr
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        if step % 3 == 0:
            ema_update(ema, net, min(0.981, 1.0 - 3.0 / (step + 4)))
        running += loss.item()
        n += 1
        if step in (1, 50) or step % 200 == 0:
            print(step, "loss", round(running / n, 5), "seconds", round(time.time() - t, 1))
            if not np.isfinite(running):
                raise ValueError("nonfinite loss")
            running = 0.0
            n = 0
        if step % a.check == 0 or step == a.steps:
            values = validate(ema, val)
            metric = float(np.mean(values))
            row = dict(step=step, mae=metric, values=values, seconds=round(time.time() - t, 1))
            with (folder / "history.jsonl").open("a") as f:
                print(json.dumps(row), file=f)
            print(row)
            if metric < best:
                best = metric
                save_weights(ema, folder)
                (folder / "best.json").write_text(json.dumps(row))
            temp = folder / "resume.tmp"
            torch.save(
                dict(
                    config=cfg,
                    net=net.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                    best=best,
                    step=step,
                    rng=rng.bit_generator.state,
                    torch=torch.get_rng_state(),
                ),
                temp,
            )
            temp.replace(folder / "resume.pt")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--lr", type=float, default=0.0016)
    p.add_argument("--seed", type=int, default=790153)
    p.add_argument("--steps", type=int, default=20000)
    p.add_argument("--check", type=int, default=800)
    p.add_argument("--batch", type=int, default=15)
    p.add_argument("--width", type=int, default=112)
    p.add_argument("--depth", type=int, default=3)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
