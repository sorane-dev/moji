"""Fit and use a robust conditional response of ink to crowding."""

import argparse
from functools import lru_cache
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from blocks import load_weights, save_weights, seed_all
from frame_edges import geometry, encode
from pieces_data import STYLES
from sources import ROOT, hash_of
from swelling import project


class Pressure(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.register_buffer("offset", torch.zeros(dim))
        self.register_buffer("factor", torch.ones(dim))
        self.net = nn.Sequential(
            nn.Linear(dim, 80),
            nn.SiLU(),
            nn.Linear(80, 80),
            nn.SiLU(),
            nn.Linear(80, 48),
            nn.SiLU(),
            nn.Linear(48, 1),
        )

    def forward(self, x):
        return self.net(((x - self.offset) * self.factor).clamp(-4.0, 4.0))[:, 0]


@lru_cache(maxsize=3)
def load_pressure(root):
    path = root / "frames"
    cfg = json.loads((path / "edges.json").read_text())
    return load_weights(Pressure(cfg["dim"]), path / "pressure.safetensors", "cpu")


@torch.inference_mode()
def adapt(model, paths, shell, scale, style):
    info, q, normal, w = geometry(paths)
    signal = encode(q, normal, paths, shell, scale, style)
    amount = model(torch.from_numpy(signal)).numpy().clip(-1.9, 2.2)
    k = 0
    result = []
    for (ops, p), meta in zip(paths, info):
        if meta is not None:
            n = len(meta[1])
            p = project(meta, p, amount[k : k + n])
            k += n
        result.append((ops, p))
    assert k == len(amount)
    return result


def learn(root, steps=6800, seed=184314, batch=1536):
    folder = root / "frames"
    seed_all(seed)
    parts = []
    hashes = []
    for k in STYLES:
        field = folder / (k + "-edges.npz")
        hashes.append(hash_of(field))
        with np.load(field) as d:
            # The split is by complete enclosing character in both styles.
            check = np.array([ord(c) % 9 == 2 for c in d["chars"]])[d["index"]]
            take = d["y"][:, 1] > 0.005
            parts.append((d["x"][take], d["y"][take], check[take]))
    x, y, val = map(np.concatenate, zip(*parts))
    xt, yt = torch.from_numpy(x[~val]), torch.from_numpy(y[~val])
    r = np.random.default_rng(seed)
    ids = r.choice(np.flatnonzero(val), min(int(val.sum()), 56000), replace=False)
    xv, yv = torch.from_numpy(x[ids]), torch.from_numpy(y[ids])
    model = Pressure(x.shape[1])
    model.offset.copy_(xt.mean(0))
    model.factor.copy_(xt.std(0).clamp_min(0.08).reciprocal())
    opt = torch.optim.AdamW(model.parameters(), lr=0.0018, weight_decay=0.027)
    record = dict(
        rows=len(x),
        observations=len(xt),
        seed=seed,
        batch=batch,
        dim=x.shape[1],
        steps=steps,
        params=sum(p.numel() for p in model.parameters()),
        origin=hashes,
    )
    print(record, flush=True)
    best = 1.0e6
    for j in range(1, steps + 1):
        ix = torch.randint(len(xt), (batch,))
        v = yt[ix]
        pred = model(xt[ix])
        err = (pred - v[:, 0]).square()
        obj = (v[:, 1] * (err + 0.22**2).sqrt()).sum() / v[:, 1].sum()
        opt.zero_grad(set_to_none=True)
        obj.backward()
        opt.param_groups[0]["lr"] = 0.0002 + 0.00188 * (0.5 + 0.5 * np.cos(j / steps * np.pi))
        opt.step()
        if j % 200 == 0 or j in (1, steps):
            with torch.inference_mode():
                z = model(xv)

                def loss(z):
                    return float((yv[:, 1] * (z - yv[:, 0]).abs()).sum() / yv[:, 1].sum())

                value = loss(z)
                base = loss(0.0)
            if value < best:
                best = value
                save_weights(model, folder, "pressure")
                record.update(step=j, value=value, identity=base)
                (folder / "edges.json").write_text(json.dumps(record, indent=1) + "\n")
            if j % 600 == 0 or j in (1, steps):
                print(j, value, base, flush=True)
    print("best", record, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--steps", type=int, default=6800)
    learn(**vars(p.parse_args()))
