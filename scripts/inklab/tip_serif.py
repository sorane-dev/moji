"""Estimate the rise of a horizontal terminal in a demonstrated typeface.

Learn departures from the panel median in units of *that hand's*
dispersion. The other stumps are supplied by the source drawing, even
if the destination does not have a match. Only source openings and a
small panel of examples from other letters are available at test time.
"""

import numpy as np
import torch
from torch import nn

from tip_arcs import STEPS
from tip_exchange import FACES
from tip_matrix import scaffold, BAND
from tip_parallel import examples, to_torch
from tip_net import mlp, initialize, Block


def rise(points, width):
    return -points[..., 1].min(-1) - width * 0.5


def decode(m, y, f):
    return (
        scaffold(f[:, 3], f[:, 2])
        + ((y * m.scale**0.76) @ m.basis + m.mean).reshape(-1, 97, 2) * BAND
    )


def others(tags, f, cast=False):
    """Encode relative positions of every other seam. No target pairing here."""
    group = tags[:, [2, 0]] if not cast else tags[:, [0, 2]]
    k = tags[:, 4] if not cast else tags[:, -1]
    _, idx, n = np.unique(group, axis=0, return_inverse=True, return_counts=True)
    idx = idx.reshape(-1)
    order = np.argsort(idx, kind="stable")
    rows = np.flatnonzero(k == 0)
    nrows = n[idx[rows]]
    parent = np.repeat(rows, nrows)
    rank = np.arange(len(parent)) - np.repeat(nrows.cumsum() - nrows, nrows)
    start = (n.cumsum() - n)[idx[parent]]
    other = order[start + rank]
    mask = other != parent
    a, b = parent[mask], other[mask]
    pos = f[:, :2] + STEPS[k] * f[:, 2:3]
    rel = (pos[b] - pos[a]) / 280
    prop = np.column_stack(
        [
            np.eye(4)[k[b]],
            rel,
            np.abs(rel),
            (f[b, 2] - 165) / 42,
            (f[b, 3] - 58) / 34,
            (f[b, 3] - f[a, 3]) / 34,
            f[b, 5] * 1.8,
            f[b, 7] * 1.8,
            (f[b, 5] - f[b, 7]) * 3,
            pos[b] / 500 - 1,
        ]
    )
    lookup = np.zeros(len(tags), dtype=np.int32)
    lookup[rows] = np.arange(len(rows))
    cols = (n[idx[rows]] - 1).max(initial=1)
    vals = np.zeros((len(rows), cols, 17), np.float32)
    col = np.arange(len(a)) - np.repeat(np.cumsum(nrows - 1) - (nrows - 1), nrows - 1)
    vals[lookup[a], col, :16] = np.clip(prop, -5, 5)
    vals[lookup[a], col, 16] = 1
    return vals, lookup


def summarize(x, peak):
    # The network sees the middle and spread of the demonstration set,
    # and scale, depth, location and slant, not the typeface name.
    q = np.percentile(peak, [10, 25, 50, 75, 90])
    scale = float(np.clip((q[4] - q[0]) * 0.5, 1.0, 20.0))
    depth = x[:, 6]
    wid = x[:, 7]
    a = (peak - q[2]) / scale
    w = np.clip(a, -2.0, 2.0)
    u = x[:, [4, 5, 6, 7, 10, 11]]
    return np.r_[
        q[2],
        scale,
        q[2] / 40 - 1,
        scale / 10 - 1,
        (q - q[2]) / scale,
        (len(a) - 16) / 12,
        depth.mean(),
        wid.mean(),
        u.std(0),
        (w[:, None] * (u - u.mean(0))).mean(0),
    ].astype(np.float32)


class Panels:
    def __init__(self, h, m):
        t = h["tags"]
        self.indices = examples(h)
        self.clean = {}
        self.pool = {}
        self.x = h["x"]
        self.h = np.zeros(len(t), np.float32)
        index = np.flatnonzero(t[:, 4] == 0)
        f = h["features"][index]
        self.h[index] = rise(decode(m, h["y"][index], f), f[:, 3])
        for j in np.unique(t[:, 0]):
            i = self.indices[j]
            self.clean[j] = i[(i >= 0) & (t[i, 4] == 0)]
            self.pool[j] = np.flatnonzero((t[:, 0] == j) & (t[:, 3] == 0) & (t[:, 4] == 0))

    def sample(self, rng=None):
        result = np.zeros((len(FACES), 24), dtype=np.float32)
        for j, indices in self.clean.items():
            if rng is not None and rng.random() < 0.62:
                indices = rng.choice(self.pool[j], rng.integers(8, 29), replace=False)
            result[j] = summarize(self.x[indices], self.h[indices])
        return result


class Rise(nn.Module):
    def __init__(self, group=True, width=80):
        super().__init__()
        self.group = group
        self.relation = mlp(16, 48, 20)
        self.shape = mlp(16 + 22 + 20, 80, width)
        self.view = mlp(448, 96, width)
        self.mix = nn.Sequential(
            Block(width), Block(width), nn.LayerNorm(width), nn.Linear(width, 1)
        )
        initialize(self.mix[-1])

    def forward(self, x, sibs, hand):
        context = self.relation(sibs[:, :, :16]) * sibs[:, :, 16:]
        joined = context.sum(1) / sibs[:, :, 16:].sum(1).clamp_min(1).sqrt()
        if not self.group:
            joined = joined * 0
        code = self.shape(torch.cat([x[:, :16], hand[:, 2:], joined], 1))
        rel = self.mix(code + self.view(x[:, 16:])).squeeze(-1)
        return hand[:, 0] + hand[:, 1] * rel


class Case:
    def __init__(self, h, device, cast=None):
        self.device = device
        t = h["tags"]
        self.hand = to_torch(t[:, 0].astype(np.int64), device)
        vals, idx = others(t, h["features"]) if cast is None else others(cast.tags, cast.feat, True)
        src = h["x"] if cast is None else np.c_[cast.queries, cast.photo]
        self.x = to_torch(src, device)
        self.idx = to_torch(idx, device)
        self.sibs = to_torch(vals, device)

    def assemble(self, p, panel):
        a, b = p.T
        return self.x[a], self.sibs[self.idx[a]], panel[self.hand[b]]
