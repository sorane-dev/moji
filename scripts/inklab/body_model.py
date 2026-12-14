"""A prior for how much space and ink each part needs.

This model never sees the target IDS string as a character ID. It reads
the structural operator, the roles, and optical observations of the
parts *in other uses*. It estimates outer margins, black centroid, ink
area and the distribution across the em, with and without same-role examples.
"""

import argparse
from pathlib import Path
import json
from time import monotonic

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from safetensors.torch import load_file, save_file

from body_data import BINS, SLOTS
from blocks import seed_all
from ids_tree import OPS
from pieces_data import STYLES
from sources import ROOT, hash_of

SCALE = torch.tensor([6.0, 6.0, 6.0, 6.0, 6.0, 6.0, 9.0])
WEIGHT = torch.tensor([1.0, 1.0, 1.0, 1.0, 0.8, 0.8, 1.2])


class Prior(nn.Module):
    def __init__(self, d=128):
        super().__init__()
        self.register_buffer("mean", torch.zeros(3, 50))
        self.register_buffer("scale", torch.ones(3, 50))
        self.register_buffer("bias", torch.zeros(len(OPS) + 1, 3, 7))
        self.inputs = nn.Linear(3 * 52, d)
        self.uses = nn.Embedding((len(OPS) + 1) * SLOTS, 36)
        self.style = nn.Embedding(len(STYLES), 12)
        self.impulse = nn.Sequential(nn.Linear(d + 48, d), nn.SiLU(), nn.Linear(d, d))
        self.combine = nn.Sequential(
            nn.Linear(d * SLOTS, d * 2), nn.SiLU(), nn.Dropout(0.08), nn.Linear(d * 2, d * SLOTS)
        )
        self.cross = nn.Sequential(nn.Linear(2 * d + 48, d), nn.SiLU(), nn.Linear(d, d), nn.SiLU())
        self.output = nn.Linear(d, 7 + BINS**2)

    def features(self, x):
        presence = (x[..., 50:51] > 0.00001).float()
        moments = (((x[..., :50] - self.mean) / self.scale).clamp(-4.0, 4.0)) * presence
        return torch.cat([moments, presence * 4.0, x[..., 50:].clamp(0.0, 6.0)], -1)

    def forward(self, x, head, style, mask):
        n = len(head)
        v = F.silu(self.inputs(x.flatten(-2)))
        role = self.uses(head[:, None] * SLOTS + torch.arange(SLOTS)[None, :])
        env = torch.cat([role, self.style(style)[:, None].expand(-1, SLOTS, -1)], -1)
        hidden = self.impulse(torch.cat([v, env], -1)) * mask[:, :, None]
        cue = self.combine(hidden.reshape(n, -1)).reshape(n, SLOTS, -1)
        z = self.cross(torch.cat([cue, hidden, env], -1))
        out = self.output(z)
        return self.bias[head] + out[:, :, :7] / SCALE, out[:, :, 7:].sigmoid().reshape(
            n, SLOTS, BINS, BINS
        )


def controls(root, style, which):
    f = root / "body-data"
    path = f / (style + "-" + which + ".npz")
    meta = json.loads((f / "manifest.json").read_text())
    assert hash_of(path) == meta["files"][path.name]
    with np.load(path) as z:
        return dict(z)


def train_data(root, model):
    a, b = (controls(root, style, "train") for style in STYLES)
    assert np.array_equal(a["head"], b["head"])
    mixed = {k: torch.from_numpy(np.concatenate([a[k], b[k]])) for k in a}
    X = torch.stack([mixed[k] for k in ("same", "different", "single")], 2)
    for j in range(X.shape[2]):
        v = X[:, :, j]
        w = v[v[:, :, -1] > 1.0e-5]
        model.mean[j] = w[:, :-1].mean(0)
        model.scale[j] = w[:, :-1].std(0).clamp(min=0.023)
    x = model.features(X)
    h = mixed["head"].long()
    kind = torch.arange(2).repeat_interleave(len(a["same"]))
    targets = mixed["truth"]
    weight = mixed["trust"]
    mask = (mixed["tokens"] > 0).float()
    for i in range(1, 1 + len(OPS)):
        m = h == i
        w = weight[m]
        mean = (targets[m] * w[:, :, None]).sum(0) / w.sum(0).clamp(min=0.0001)[:, None]
        model.bias[i] = mean
    return (x, h, kind, mask), targets, weight, mixed["light"].float()


def objective(bounds, table, truth, weight, light):
    score = F.smooth_l1_loss(
        (bounds - truth) * SCALE, torch.zeros_like(bounds), beta=0.20, reduction="none"
    )
    value = (score * WEIGHT).mean(2)
    shape = F.mse_loss(table, light, reduction="none").mean((2, 3))
    return ((value + 2.15 * shape) * weight).sum() / weight.sum().clamp(min=0.1)


def train(root, steps, batch, seed, d, inspect):
    seed_all(seed)
    t = monotonic()
    net = Prior(d)
    (x, h, style, mask), z, w, y = train_data(root, net)
    n = len(h) // 2
    select = torch.arange(n)
    val = (select * 2333 + 5) % 25 == 0
    train = torch.nonzero((w.sum(1) > 0.1) & ~(val.repeat(2) & inspect)).flatten()
    print(len(train), "initialized", round(monotonic() - t, 2), flush=True)
    opt = torch.optim.AdamW(net.parameters(), lr=0.002, betas=(0.9, 0.98))
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=0.0021, total_steps=steps, pct_start=0.07, cycle_momentum=False
    )
    log = []
    for step in range(1, steps + 1):
        ix = train[torch.randint(len(train), (batch,))]
        # Some trials have no evidence in the right role or no standalone.
        draw = torch.rand(batch, SLOTS, 3)
        chance = torch.tensor([0.33, 0.1, 0.13])[None, None]
        drop = draw > chance
        null = ~drop.any(2)
        drop[:, :, 1] |= null
        inputs = x[ix] * drop[:, :, :, None]
        bounds, table = net(inputs, h[ix], style[ix], mask[ix])
        loss = objective(bounds, table, z[ix], w[ix], y[ix])
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.5)
        opt.step()
        sched.step()
        if step == 1 or step % 400 == 0 or step == steps:
            net.eval()
            with torch.no_grad():
                v = torch.nonzero(val.repeat(2)).flatten()
                inp = x[v].clone()
                valid = w[v] > 0.55
                actual = z[v]
                predictions = [net.bias[h[v]]]
                for off in (False, True):
                    if off:
                        inp[:, :, 0] = 0.0
                    predictions.append(net(inp, h[v], style[v], mask[v])[0])

                def errors(pred):
                    e = abs(pred - actual)[valid]
                    return [
                        round(float(i), 4)
                        for i in [
                            e[:, :4].mean() * 1000,
                            e[:, 4:6].mean() * 1000,
                            e[:, 6].mean() * 100,
                        ]
                    ]

                log.append([step, float(loss.detach()), *[errors(p) for p in predictions]])
                print(log[-1], round(monotonic() - t, 2), flush=True)
            net.train()
    directory = root / ("body-pilot" if inspect else "body-model")
    directory.mkdir(exist_ok=True, parents=True)
    f = directory / "model.safetensors"
    save_file(net.state_dict(), str(f))
    cfg = dict(
        table=hash_of(root / "body-data/manifest.json"),
        model=hash_of(f),
        steps=steps,
        d=d,
        seed=seed,
        batch=batch,
        within_training=True,
        inspect=inspect,
        trace=log,
    )
    (directory / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")


def open_net(root):
    p = root / "body-model"
    cfg = json.loads((p / "config.json").read_text())
    assert cfg["table"] == hash_of(root / "body-data/manifest.json")
    assert cfg["model"] == hash_of(p / "model.safetensors")
    net = Prior(cfg["d"])
    net.load_state_dict(load_file(str(p / "model.safetensors")))
    return net.eval()


class Context:
    def __init__(self, root, lib, net=None):
        self.lib = lib
        self.style = lib.book.style
        self.net = net if net is not None else open_net(root)
        self.catalog = controls(root, self.style, "catalog")
        self.tokens = {s: i for i, s in enumerate(self.catalog["words"])}
        self.ident = hash_of(root / "body-model/config.json")

    def evidence(self, keys):
        c = self.catalog
        x = np.zeros((3, 3, 51), np.float32)
        for j, key in enumerate(keys):
            tok = self.lib.book.index.get(tuple(key), 0)
            u = self.tokens.get(key[2], 0)
            if tok:
                x[j, 0] = c["same"][tok]
                x[j, 1] = c["other"][tok]
            else:
                x[j, 1] = c["any"][u]
            x[j, 2] = c["whole"][u]
        return x

    @torch.inference_mode()
    def batch(self, formulas, no_same=False):
        if not formulas:
            return []
        op = torch.tensor([OPS.index(k[0][0]) + 1 for k in formulas])
        style = torch.full_like(op, STYLES.index(self.style))
        mask = torch.tensor([[float(j < len(k)) for j in range(SLOTS)] for k in formulas])
        x = self.net.features(torch.from_numpy(np.stack([self.evidence(k) for k in formulas])))
        if no_same:
            x[:, :, 0] = 0.0
        b, h = self.net(x, op, style, mask)
        return list(zip(b.numpy(), h.numpy(), strict=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--steps", type=int, default=8000)
    p.add_argument("--seed", type=int, default=343530)
    p.add_argument("--batch", type=int, default=192)
    p.add_argument("--d", type=int, default=128)
    p.add_argument("--inspect", action="store_true")
    train(**vars(p.parse_args()))
