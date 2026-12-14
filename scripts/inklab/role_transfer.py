"""Learn the change of a symbol's spatial effect when it changes role.

Use paired observations in other positions. A fifth, "whole", position is
available if the symbol was a *training* compound. Its representation uses
only the sum of the two learned role effects, never a bitmap of the letter.
"""

import argparse
import copy
import json
from pathlib import Path
import time

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import ema_update, save_weights, seed_all, Local, Mod, pack, unpack
from role_data import Lexicon
from role_expand import symbol, spell
from sources import ROOT, hash_of


def term(bank, c, i, whole):
    if i == 4:
        q = whole[c]
        a, b, d = bank.ids(q)
        return bank.effects[[a, b, d]].astype("float32").sum(0), 1
    s = spell(c, i)
    idx = bank.index[s]
    return bank.effects[idx].astype("float32") + 0.5 * bank.effects[bank.index[s[0]]].astype(
        "float32"
    ), int(bank.count[idx])


def calc_bounds(sd):
    y = sd[:, 0].sum(0)
    gate = np.maximum(y - np.median(y) * 0.6, 0.0) ** 2
    rect = []
    for axis in [0, 1]:
        score = gate.sum(axis=axis)
        s = score.cumsum()
        lo, hi = np.interp(np.array([0.035, 0.965]) * s[-1], s - 0.5 * score, np.arange(64) + 0.5)
        rect.append(((lo + hi) / 2, max(hi - lo, 1)))
    return rect


def collect(root, seed):
    base = Lexicon(root, "role-more")
    whole = {c: q for c, q, _ in json.loads((root / "role-more/training.json").read_text())}
    letters = sorted({symbol(k) for k in base.index if len(k) == 3})
    # Internal validation removes paired examples for every role of the
    # held-out symbol. This check evaluates conditional prediction of terms,
    # not generalization to new characters by the whole generator.
    reserved = set(np.random.default_rng(seed).choice(letters, len(letters) // 10, replace=False))
    entries = []
    roles = []
    count = []
    train = []
    valid = []
    source = []
    for c in letters:
        cells = [i for i in range(4) if spell(c, i) in base.index] + ([4] if c in whole else [])
        indices = []
        for i in cells:
            data, n = term(base, c, i, whole)
            indices.append(len(entries))
            entries.append(data.transpose(0, 3, 1, 2).reshape(4, 64, 64))
            roles.append(i)
            count.append(n)
            source.append(c not in reserved)
        for a in indices:
            for b in indices:
                if a != b and roles[b] != 4:
                    (train if c not in reserved else valid).append([a, b])
    a = np.stack(entries)
    r = np.asarray(roles)
    w = np.asarray(count)
    means = []
    bounds = []
    for k in range(5):
        m = (r == k) & np.array(source)
        weights = np.minimum(w[m], 20) ** 0.45
        avg = np.average(a[m], axis=0, weights=weights)
        sd = np.average((a[m] - avg) ** 2, axis=0, weights=weights) ** 0.5
        bounds.append(calc_bounds(sd.reshape(2, 2, 64, 64)))
        means.append(avg)
    return dict(
        terms=torch.tensor(a),
        pos=torch.tensor(r),
        counts=torch.tensor(w, dtype=torch.float32),
        train=torch.tensor(train),
        valid=torch.tensor(valid),
        center=torch.tensor(np.stack(means), dtype=torch.float32),
        bounds=torch.tensor(bounds, dtype=torch.float32),
    )


def grid():
    u = torch.arange(64).float() + 0.5
    y, x = torch.meshgrid(u, u, indexing="ij")
    return torch.stack([x, y], -1)


class Shift(nn.Module):
    def __init__(self, d=24):
        super().__init__()
        self.register_buffer("means", torch.zeros(5, 4, 64, 64))
        self.register_buffer("bounds", torch.zeros(5, 2, 2))
        self.register_buffer("xy", grid())
        self.input = nn.Linear(16 * 4, d)
        self.style = nn.Sequential(nn.Linear(10, d * 4), nn.SiLU(), nn.Linear(d * 4, d * 4))
        self.b0 = Mod(d, d * 4)
        self.d1 = nn.Linear(4 * d, 2 * d)
        self.b1 = Mod(2 * d, d * 4)
        self.d2 = nn.Linear(8 * d, 4 * d)
        self.high = nn.ModuleList([Mod(4 * d, 4 * d) for _ in range(2)])
        self.u1 = nn.Linear(d * 4, d * 8)
        self.m1 = nn.Linear(d * 4, d * 2)
        self.b2 = Mod(2 * d, d * 4)
        self.u2 = nn.Linear(d * 2, d * 4)
        self.m2 = nn.Linear(d * 2, d)
        self.b3 = Mod(d, d * 4)
        self.head = nn.Sequential(Local(d, d), nn.SiLU(), nn.Linear(d, 24))
        nn.init.zeros_(self.head[-1].weight)
        nn.init.zeros_(self.head[-1].bias)

    def forward(self, x, a, b, n, only_prior=False):
        # The two envelopes follow the variation seen over different letters
        # in that position. No hand-specified half-width, seam or part mask.
        center = self.bounds[:, :, 0]
        spread = self.bounds[:, :, 1]
        xy = (self.xy[None] - center[b, None, None, :]) * (spread[a] / spread[b])[
            :, None, None, :
        ] + center[a, None, None, :]
        view = xy / 32.0 - 1.0
        shade = x - self.means[a]

        def sample(q):
            return F.grid_sample(
                shade, q, align_corners=False, mode="bilinear", padding_mode="zeros"
            )

        z = sample(view)
        prior = self.means[b] + z
        if only_prior:
            return prior
        cond = torch.cat((F.one_hot(a, 5), F.one_hot(b, 4), n.log1p()[:, None] / 3.0), -1)
        flags = self.style(cond.float())[:, None]
        raw = torch.cat((z, prior, x, self.means[b]), 1).permute(0, 2, 3, 1)
        lo = self.b0(self.input(pack(raw)), flags)
        mid = self.b1(self.d1(pack(lo)), flags)
        h = self.d2(pack(mid))
        for m in self.high:
            h = m(h, flags)
        h = self.b2(self.m1(torch.cat((mid, unpack(self.u1(h))), -1)), flags)
        h = self.b3(self.m2(torch.cat((lo, unpack(self.u2(h))), -1)), flags)
        f = unpack(self.head(h))
        # Share the optical displacement between cuts and predict distinct
        # changes of shape for the two stroke styles.
        delta = 4.5 * torch.tanh(f[..., :2])
        return self.means[b] + sample(view + delta / 32.0) + 0.48 * f[..., 2:].permute(0, 3, 1, 2)


def run(root, steps, seed, batch, resume):
    seed_all(seed)
    folder = root / "role-swap"
    folder.mkdir(exist_ok=True)
    data = collect(root, seed)
    net = Shift()
    net.means.copy_(data["center"])
    net.bounds.copy_(data["bounds"])
    cfg = dict(
        train=len(data["train"]),
        valid=len(data["valid"]),
        steps=steps,
        seed=seed,
        batch=batch,
        params=sum(p.numel() for p in net.parameters()),
        lexicon=hash_of(root / "role-more/lexicon.npz"),
    )
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    opt = torch.optim.AdamW(net.parameters(), lr=0.0007, weight_decay=0.026)
    trains = data["train"]
    check = data["valid"]
    conf = data["counts"][trains[:, 1]].float().clamp(max=25) ** 0.40

    def draw(batch):
        s, t = batch.T
        return (data["terms"][s], data["pos"][s], data["pos"][t], data["counts"][s]), data["terms"][
            t
        ]

    @torch.inference_mode()
    def metric(prior=False):
        errs = []
        for ids in check.split(32):
            x, target = draw(ids)
            result = ema(*x, only_prior=prior)
            errs.append((result - target).abs().mean((1, 2, 3)))
        return float(torch.cat(errs).mean())

    state = folder / "resume.pt"
    best = 1.0e6
    start = 0
    if resume and state.exists():
        v = torch.load(state, weights_only=True, map_location="cpu")
        assert v["cfg"] == cfg
        net.load_state_dict(v["model"])
        ema.load_state_dict(v["ema"])
        opt.load_state_dict(v["opt"])
        best = v["best"]
        start = v["step"]
        torch.set_rng_state(v["rng"])
    base = metric(True)
    print(
        cfg,
        "from",
        start,
        "prior",
        base,
        "boxes",
        data["bounds"].round(decimals=1).tolist(),
        flush=True,
    )
    t = time.monotonic()
    for i in range(start + 1, steps + 1):
        x, truth = draw(trains[torch.multinomial(conf, batch, True)])
        output = net(*x)
        diff = output - truth
        pixel = torch.sqrt(diff.square() + 0.033**2)
        value = pixel.mean() + 0.09 * sum((diff.diff(dim=k)).abs().mean() for k in (2, 3))
        opt.zero_grad(set_to_none=True)
        value.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 0.8)
        opt.param_groups[0]["lr"] = 0.0001 + 0.00062 * 0.5 * (1 + np.cos(np.pi * i / steps))
        opt.step()
        if i % 3 == 0:
            ema_update(ema, net, min(0.972, 1.0 - 4.0 / (i + 6)))
        if i % 320 == 0 or i in (1, 50, steps):
            score = metric()
            print(
                i,
                round(float(value.detach()), 6),
                round(score, 6),
                round(time.monotonic() - t, 1),
                flush=True,
            )
            if score < best:
                best = score
                (folder / "config.json").write_text(
                    json.dumps(dict(**cfg, best=score, prior=base, step=i), indent=1) + "\n"
                )
                save_weights(ema, folder)
            temp = state.with_suffix(".partial")
            torch.save(
                dict(
                    cfg=cfg,
                    best=best,
                    step=i,
                    rng=torch.get_rng_state(),
                    model=net.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                ),
                temp,
            )
            temp.replace(state)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--steps", type=int, default=5760)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--seed", type=int, default=221378)
    p.add_argument("--resume", action="store_true")
    run(**vars(p.parse_args()))
