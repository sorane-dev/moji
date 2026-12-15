"""Transfer the endings of unseen characters between printed faces.

Start at the masked-arc model. A query is the erased drawing in one
font. Targets and the few-shot panel are from a different font. No
KAGE drawing is used to train the model or choose its checkpoint.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json
import numpy as np
import torch

from blocks import seed_all, save_weights
from cool import pace
from sources import ROOT, hash_of
from tip_parallel import Bank, Validation, parallel, data, to_torch
from tip_net import restore
from tip_matrix import Matrix, BAND


def score(s):
    return float(
        np.mean(s["dev"]["parallel"])
        + 0.25 * np.mean(s["valid"]["parallel"])
        + 0.15 * np.mean(s["dev"]["same"])
    )


class Detail:
    """Supervise a functional landmark without giving it as input.

    On serifs and hooks this is the reach *past the shoulder*. A
    different stroke thickness must not count as a longer hook. For
    the two falling strokes we use the transverse position
    of the tip, averaged near the peak to avoid jumps at a flat end.
    All coordinates are in units of BAND.
    """

    def __init__(self, bank, m, device):
        self.f = bank.f
        self.mean = to_torch(m.mean.reshape(1, 97, 2), device)
        t = torch.linspace(0.0, 1.0, 97, device=device)
        self.axis = torch.stack((torch.sin(t * torch.pi), 0.5 - t), 1) / BAND
        self.axis[-1, 0] = 0.0
        self.basis = to_torch(m.basis, device)
        self.norm = to_torch(m.scale**0.76, device)

    def detail(self, p, width):
        x, y = p.unbind(-1)
        norm = torch.softmax(x * (BAND / 4.0), 1)
        fall = (norm * y).sum(1)
        up = -y.amin(1) - width * 0.5
        left = y.amax(1) - width * 0.5
        return torch.stack((up, fall, fall, left), 1)

    def __call__(self, pairs, k, y, disp):
        a, b = pairs.T
        src = self.f[a, 2:4]
        dst = self.f[b, 2:4]
        target = ((y * self.norm) @ self.basis).view(-1, 97, 2) + self.mean
        g = self.detail(target + dst[:, None] * self.axis, dst[:, 1] / BAND)
        estimate = self.detail(target + disp + src[:, None] * self.axis, src[:, 1] / BAND)
        diff = ((g - estimate) * k).sum(-1)
        return (diff.square() + 0.0001).sqrt().mean()


def acquaintances(t, f, rows, rng):
    """Another terminal rendered between the same two typefaces.

    Close widths, depth and heading are useful controls when they
    exist. Never use the size of the actual difference for matching.
    """
    a, b = rows.T
    side = t[a, 0]
    hand = t[b, 0]
    layer = f[a, 2]
    q, r = f[a], f[b]
    course = np.rint((q[:, 5] + q[:, 7] + r[:, 5] + r[:, 7]) * 3.0)
    width = np.rint((q[:, 3] + r[:, 3]) * 0.125)
    order = np.lexsort((rng.random(len(a)), r[:, 3], q[:, 3], width, course, layer, hand, side))
    # Nearest index on either side in the ordered list. Avoid forming
    # an all-by-all distance matrix of the 1.8 million queries.
    partner = np.arange(len(order), dtype=np.int32)
    best = np.full(len(a), np.inf)
    for step in [-1, 1, -2, 2]:
        prev = np.roll(order, step)
        ok = (
            (t[a[order], 2] != t[a[prev], 2])
            & (side[order] == side[prev])
            & (hand[order] == hand[prev])
            & (layer[order] == layer[prev])
        )
        d = (
            abs(q[order, 3] - q[prev, 3])
            + abs(r[order, 3] - r[prev, 3])
            + 24
            * (
                abs(q[order, 5] - q[prev, 5])
                + abs(q[order, 7] - q[prev, 7])
                + abs(r[order, 5] - r[prev, 5])
                + abs(r[order, 7] - r[prev, 7])
            )
        )
        use = ok & (d < best[order])
        partner[order[use]] = prev[use]
        best[order[use]] = d[use]
    assert (side[partner] == side).all() and (hand[partner] == hand).all()
    assert (layer == layer[partner]).all()
    return np.column_stack([rows, rows[partner]])


class Pairs:
    def __init__(self, h, o):
        t = h["tags"]
        f = h["features"]
        a = parallel(t, f)
        self.groups = [a[t[a[:, 0], 4] == k] for k in range(4)]
        self.same = [np.flatnonzero((t[:, 3] == 0) & (t[:, 4] == k)) for k in range(4)]
        self.counts = [len(g) for g in self.groups]
        self.n = o.batch // (8 if o.duet else 4)
        self.own = round(o.same * self.n)
        assert o.batch % 8 == 0
        self.same = [np.c_[g, g] for g in self.same]
        if o.duet:
            rng = np.random.default_rng(o.seed + 11)
            self.groups = [acquaintances(t, f, g, rng) for g in self.groups]
            self.same = [acquaintances(t, f, g, rng) for g in self.same]

    def draw(self, rng):
        z = []
        for k, g in enumerate(self.groups):
            q = rng.choice(self.same[k], self.own)
            z.append(g[rng.integers(len(g), size=self.n - self.own)])
            z.append(q)
        a = np.vstack(z).astype(np.int32)
        return np.vstack(np.split(a, a.shape[1] // 2, axis=1))


def train(o):
    seed_all(o.seed)
    rng = np.random.default_rng(o.seed)
    folder = o.root / "nibs"
    dest = folder / o.out
    dest.mkdir(exist_ok=True)
    net, cfg = restore(folder / o.start, o.device)
    m = Matrix(o.root)
    assert m.stamp == cfg["basis"]
    dev = {k: Validation(o.root, k, o.device) for k in ("dev", "valid")}
    h = data(o.root, "train")
    pool = Pairs(h, o)
    print("cross", pool.counts, "self", list(map(len, pool.same)))
    bank = Bank(h, o.device)
    detail = Detail(bank, m, o.device) if o.accent else None
    options = vars(o).copy()
    del options["root"]
    info = dict(
        network=cfg["network"],
        basis=m.stamp,
        options=options,
        pairs=pool.counts,
        start=hash_of(folder / o.start / "model.safetensors"),
        training=hash_of(folder / "exchange" / "train.npz"),
    )
    optim = torch.optim.AdamW(net.parameters(), lr=o.lr, weight_decay=0.03)
    phase = torch.optim.lr_scheduler.OneCycleLR(
        optim,
        max_lr=o.lr,
        total_steps=o.steps,
        pct_start=0.10,
        div_factor=9.0,
        final_div_factor=12.0,
    )
    basis = to_torch(m.basis, o.device)
    norm = to_torch(m.scale**0.76, o.device)
    w = norm**0.38
    w = w / w.mean()
    gain = (0.38 / norm.pow(0.70)).clamp(max=1.0)
    best = np.inf
    log = []
    history = []
    t0 = monotonic()
    for step in range(o.steps + 1):
        if step:
            net.train()
            pairs = to_torch(pool.draw(rng), o.device)
            z, y = bank.batch(pairs)
            if step % 8 == 1:
                refs = bank.reference(rng)
            r = refs
            if o.translate and step % 4:
                x, v, mask = refs
                offsets = torch.randn((len(x), 4, len(norm)), device=x.device) * gain * o.translate
                r = x, v + x[:, :, :4] @ offsets, mask
                y = y + (offsets[z[2]] * z[0][:, :4, None]).sum(1)
            e, u = net(z, r, y)
            disp = ((e * norm) @ basis).view(-1, 97, 2)
            path = (disp.square() + 0.00004).sum(-1).sqrt().mean()
            turn = torch.diff(disp, dim=1).abs().mean()
            robust = ((e.square() + 0.003**2).sqrt() * w).mean()
            flow = (u.square() + 0.05**2).sqrt().mean()
            loss = path + 1.3 * turn + 0.34 * robust + 0.50 * flow
            if detail is not None:
                loss = loss + o.accent * detail(pairs, z[0][:, :4], y, disp)
            if o.duet:
                first, second = disp.chunk(2, dim=0)
                # A shared shift for a whole family vanishes here.
                # When a matched pair has identical terminals this term
                # suppresses invented variation, otherwise it rewards
                # reproducing the direction and size of the difference.
                diff = first - second
                agreement = (diff.square() + 0.000006).sum(-1).sqrt().mean()
                loss = loss + o.duet * agreement
            optim.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            optim.step()
            phase.step()
            pace(o.device)
            history.append(torch.stack([path.detach(), turn.detach(), flow.detach()]))
        if step % o.every == 0 or step == o.steps:
            validation = {k: v.assess(net) for k, v in dev.items()}
            value = score(validation)
            loss = torch.stack(history).mean(0).tolist() if history else []
            history = []
            brief = [
                round(float(np.mean(r[mode])), 3)
                for r in validation.values()
                for mode in ["parallel", "same"]
            ]
            print(
                step,
                round(value, 4),
                brief,
                "per role",
                np.round(validation["dev"]["parallel"], 2).tolist(),
                round(monotonic() - t0, 1),
                flush=True,
            )
            row = dict(step=step, score=value, fit=loss, validation=validation)
            log.append(row)
            if value < best:
                best = value
                save_weights(net, dest)
                (dest / "config.json").write_text(
                    json.dumps(dict(**info, best=row), indent=1) + "\n"
                )
            (dest / "log.json").write_text(json.dumps(log, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--out", default="parallel")
    p.add_argument("--start", default="echo-long")
    p.add_argument("--seed", type=int, default=442177)
    p.add_argument("--batch", type=int, default=512)
    p.add_argument("--steps", type=int, default=8400)
    p.add_argument("--every", type=int, default=600)
    p.add_argument("--same", type=float, default=0.25)
    p.add_argument("--lr", type=float, default=0.00055)
    p.add_argument("--translate", type=float, default=0.20)
    p.add_argument("--accent", type=float, default=0.0)
    p.add_argument("--duet", type=float, default=0.0)
    train(p.parse_args())
