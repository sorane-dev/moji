"""Matched positions across printed typefaces.

Training pairs share character, KanjiVG stroke, terminal class and cut
depth, never a typeface. None of these matching keys is a model input
except the cut depth and the visible class. Model selection can use
pairs of real typefaces with no KAGE strokes in either position.
"""

import numpy as np
import torch

from tip_exchange import FACES
from tip_matrix import Matrix, BAND, REF_MAX, scaffold


def data(root, scope):
    with np.load(root / "nibs" / "exchange" / (scope + ".npz")) as z:
        return {k: z[k] for k in ("tags", "features", "x", "y")}


def parallel(t, f):
    r = np.flatnonzero(t[:, 3] != 4)
    table = np.c_[t[r, 2], t[r, 4:6], f[r, 2]]
    _, which, size = np.unique(table, axis=0, return_inverse=True, return_counts=True)
    which = which.reshape(-1)
    order = np.argsort(which, kind="stable")
    n = size[which[order]]
    left = np.repeat(np.arange(len(order)), n - 1)
    start = (np.cumsum(size) - size)[which[order]][left]
    sub = np.arange(len(left)) - (np.cumsum(n - 1) - n + 1)[left]
    right = start + sub + (start + sub >= left)
    a, b = r[order[left]], r[order[right]]
    assert (t[a, 0] != t[b, 0]).all()
    assert (t[a, 2:] == t[b, 2:]).all()
    assert (f[a, 2] == f[b, 2]).all()
    return np.c_[a, b].astype(np.int32)


def examples(h):
    t = h["tags"]
    z = np.full((len(FACES), REF_MAX), -1, np.int32)
    for j in np.unique(t[:, 0]):
        ids = np.flatnonzero((t[:, 0] == j) & (t[:, 3] == 4))
        assert 1 <= len(ids) <= REF_MAX
        assert len(np.unique(t[ids, 2])) <= 16
        z[j, : len(ids)] = ids
    return z


def to_torch(a, device):
    return torch.as_tensor(a, device=device)


class Bank:
    def __init__(self, h, device):
        self.device = device
        self.x = to_torch(h["x"], device)
        self.f = to_torch(h["features"], device)
        self.y = to_torch(h["y"], device)
        self.ids = to_torch(h["tags"][:, 0].astype(np.int64), device)
        self.examples = examples(h)
        self.refs = self.reference()
        self.train_pool = {}
        for family in np.unique(h["tags"][:, 0]):
            self.train_pool[family] = np.flatnonzero(
                (h["tags"][:, 0] == family) & (h["tags"][:, 3] == 0)
            )

    def reference(self, rng=None):
        z = self.examples.copy()
        if rng is not None:
            for family, pool in self.train_pool.items():
                if len(pool) and rng.random() < 0.64:
                    n = int(rng.integers(24, REF_MAX + 1))
                    z[family, :n] = rng.choice(pool, n, replace=False)
                    z[family, n:] = -1
        idx = to_torch(z, self.device)
        # Avoid zero denominators for families outside this split. Their
        # demonstrations will never be addressed.
        mask = idx >= 0
        mask[:, 0] = True
        return self.x[idx, :16], self.y[idx], mask

    def batch(self, pairs):
        left, right = pairs.T
        x = self.x[left]
        return (x[:, :16], x[:, 16:], self.ids[right]), self.y[right]


def trial(h, name, seed=9896, limit=None):
    t = h["tags"]
    keep = np.flatnonzero(t[:, 3] != 4)
    if name == "same":
        u = np.c_[keep, keep].astype(np.int32)
    elif name == "parallel":
        u = parallel(t, h["features"])
    else:
        raise ValueError(name)
    kind = t[u[:, 0], 4]
    if limit is not None:
        rng = np.random.default_rng(seed)
        select = np.concatenate(
            [rng.permutation(np.flatnonzero(kind == k))[:limit] for k in range(4)]
        )
        return u[select]
    return u


def reference_shapes(root, h):
    t = h["tags"]
    points = np.empty((len(t), 97, 2), np.float32)
    for family in np.unique(t[:, 0]):
        idx = np.flatnonzero(t[:, 0] == family)
        folder = "dev" if family >= 21 else "data"
        with np.load(root / "nibs" / folder / (FACES[family] + ".npz")) as z:
            ids = t[idx, 1]
            assert np.array_equal(z["row"][ids, :4], t[idx, 2:6])
            points[idx] = z["target"][ids]
    return points


def means(v, kind):
    return [round(float(v[kind == k].mean()), 6) for k in range(4)]


class Validation:
    """Use validation glyphs across two prints, before any vector fitting."""

    def __init__(self, root, scope, device, limit=900):
        self.bank = bank = Bank(h := data(root, scope), device)
        self.checks = {}
        m = Matrix(root)
        self.basis = to_torch(m.basis, device)
        self.norm = to_torch(m.scale**0.76, device)
        point = reference_shapes(root, h)
        t = h["tags"]
        f = h["features"]
        for mode in ("parallel", "same"):
            z = trial(h, mode, limit=limit)
            i, j = z.T
            feat = f[i]
            plain = scaffold(feat[:, 3], feat[:, 2])
            target = point[j]
            anchor = plain + (m.mean.reshape(1, 97, 2) * BAND)
            goal = to_torch((anchor - target).astype(np.float32), device)
            self.checks[mode] = (to_torch(z, device), goal, t[j, 4])
        self.refs = bank.refs

    @torch.inference_mode()
    def assess(self, net):
        from cool import pace

        net.eval()
        result = {}
        for mode, (z, rest, kind) in self.checks.items():
            error = []
            for k in range(0, len(z), 768):
                p = z[k : k + 768]
                x, _ = self.bank.batch(p)
                y = net.encode(x, self.refs)[1]
                disp = ((y * self.norm) @ self.basis).view(-1, 97, 2) * BAND + rest[k : k + len(p)]
                error.append(disp.norm(dim=-1).mean(1))
                pace(self.bank.device)
            vals = means(torch.cat(error).cpu().numpy(), kind)
            result[mode] = vals
        return result
