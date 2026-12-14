"""Fit a cyclic local regression for three unseen weight instances."""

import argparse
import copy
import json
import time
import numpy as np
from pathlib import Path
import torch
from torch.nn import functional as F

from sources import ROOT
from outline_data import FAMILIES, links
from outline_net import NodeNet, SCALE, normalize, eval_nodes
from blocks import ema_update, save_weights, seed_all
from cool import pace


def extract(root, name, split):
    with np.load(root / "outline" / name / (split + ".npz")) as stream:
        p = stream["p"]
        # The target is displacement from the same static Regular cut.
        d = (p[:, 1:] - p[:, :1]).reshape(-1, 6)
        arrays = stream["f"].astype("float32"), stream["b"], d, stream["ends"]
        return arrays


def regress(x, y):
    # Affine, axis-aware widening plus miter and normal. Fit per family.
    x = x.astype("float64")
    return np.linalg.solve(x.T @ x + np.eye(x.shape[1]) * 0.05, x.T @ y.astype("float64")).astype(
        "float32"
    )


def make_dataset(root, out):
    train = [extract(root, f, "train") for f in FAMILIES]
    # Equal family weights for feature moments.
    mu = np.mean([a.mean(0, dtype="float64") for a, _, _, _ in train], 0)
    sd = np.sqrt(
        np.mean(
            [np.mean((a - mu.astype("float32")) ** 2, 0, dtype="float64") for a, _, _, _ in train],
            0,
        )
    ).clip(0.015, None)
    mu, sd = mu.astype("float32"), sd.astype("float32")
    reg = np.stack([regress(b, d) for _, b, d, _ in train])
    np.savez(out / "stats.npz", mu=mu, sd=sd, reg=reg)

    def pack(data):
        features, table, ends = [], [], []
        for i, (a, b, d, e) in enumerate(data):
            features.append(normalize(a, i, mu, sd))
            table.append((d - b @ reg[i]) / SCALE)
            ends.append(e)
        prev, nxt = links(np.concatenate(ends))
        graph = np.stack([prev, np.arange(len(prev)), nxt], 1)
        return (
            np.concatenate(features),
            np.concatenate(table),
            graph,
            np.cumsum([0] + list(map(len, table))),
        )

    full = pack(train)
    del train
    validation = pack([extract(root, f, "val") for f in FAMILIES])
    return full, validation


@torch.no_grad()
def validate(net, args):
    xx, y, g, bounds = args
    out = []
    for i, j in zip(bounds, bounds[1:]):
        pred = eval_nodes(net, xx[i:j], g[i:j, 0] - i, g[i:j, 2] - i)
        out.append(float(np.abs(y[i:j] - pred).mean()))
    return out


def train(a):
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    dev = a.device
    folder = a.root / "outline-model"
    folder.mkdir(exist_ok=True, parents=True)
    (x, y, indices, bounds), valid = make_dataset(a.root, folder)
    features = torch.from_numpy(x).to(dev)
    target = torch.from_numpy(y).to(dev)
    links = torch.from_numpy(indices).to(dev)
    net = NodeNet(a.d).to(dev)
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    opt = torch.optim.AdamW(
        net.parameters(), lr=a.lr, betas=(0.9, 0.98), weight_decay=0.012, foreach=True
    )
    cfg = dict(
        d=a.d,
        parameters=sum(p.numel() for p in net.parameters()),
        sources=FAMILIES,
        counts=np.diff(bounds).tolist(),
        steps=a.steps,
        seed=a.seed,
        batch=a.batch,
        device=dev,
        lr=a.lr,
    )
    (folder / "config.json").write_text(json.dumps(cfg, indent=1))
    print(cfg)
    start = time.time()
    best = 1.0e6
    total = 0.0
    offset = 0
    if a.resume:
        checkpoint = torch.load(folder / "resume.pt", weights_only=True, map_location=dev)
        assert checkpoint["config"] == cfg
        offset = checkpoint["step"]
        best = checkpoint["best"]
        net.load_state_dict(checkpoint["model"])
        ema.load_state_dict(checkpoint["ema"])
        opt.load_state_dict(checkpoint["opt"])
        rng.bit_generator.state = checkpoint["rng"]
    for step in range(offset + 1, a.steps + 1):
        # Balanced by family. Paired each point with the next point to supervise
        # handle differences, including the final edge of every closed loop.
        kind = rng.integers(0, len(FAMILIES), size=a.batch)
        ix = torch.from_numpy(rng.integers(bounds[kind], bounds[kind + 1])).to(dev)
        both = torch.cat([ix, links[ix, 2]])
        g = links[both]
        p = features[g]
        truth = target[both]
        pred = net(p)
        err = pred - truth
        local = F.smooth_l1_loss(pred, truth, beta=0.14)
        shape = F.smooth_l1_loss(err[: a.batch], err[a.batch :], beta=0.11)
        loss = local + 0.22 * shape
        lr = float(
            a.lr * min(step / 400, 1) * (0.06 + 0.94 * np.cos(step / a.steps * np.pi / 2) ** 2)
        )
        for group in opt.param_groups:
            group["lr"] = lr
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        if step % 4 == 0:
            ema_update(ema, net, min(0.973, 1 - 4 / (step + 5)))
        pace(dev)
        total += loss.item()
        if step == 1 or step % 250 == 0:
            print(
                step,
                "loss",
                round(total / (1 if step == 1 else 250), 5),
                "sec",
                round(time.time() - start, 2),
            )
            total = 0.0
        if step % a.check == 0 or step == a.steps:
            vals = validate(copy.deepcopy(ema).cpu(), valid)
            metric = float(np.mean(vals))
            row = dict(step=step, mean=metric, values=vals, sec=time.time() - start)
            print(row)
            with (folder / "curve.jsonl").open("a") as f:
                print(json.dumps(row), file=f)
            if metric < best:
                best = metric
                save_weights(ema, folder)
                (folder / "best.json").write_text(json.dumps(row))

            tmp = folder / "resume.tmp"
            torch.save(
                dict(
                    model=net.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                    step=step,
                    config=cfg,
                    best=best,
                    rng=rng.bit_generator.state,
                ),
                tmp,
            )
            tmp.replace(folder / "resume.pt")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", type=int, default=1200)
    p.add_argument("--batch", type=int, default=1536)
    p.add_argument("--steps", type=int, default=18000)
    p.add_argument("--seed", type=int, default=99351)
    p.add_argument("--device", default="cpu")
    p.add_argument("--lr", type=float, default=0.0018)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--d", type=int, default=160)
    train(p.parse_args())
