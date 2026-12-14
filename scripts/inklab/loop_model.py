"""A learned distribution of intact cubic drawings for every observed role.

Two regressions predict coefficients in each compatible outline family.
One reads the other parts' optical summaries. The second reads a coarse
joint prediction, only in cells whose ink changes across that family.
The stored parameters contain no whole-glyph cache or reference bitmaps.
"""

import json
from pathlib import Path
from functools import lru_cache

import numpy as np
from scipy.linalg import solve

from loop_data import reconstruct
from sources import hash_of

WIDTH = 64
AXES = 10
BINS = 720
DETAILS = [
    "probability",
    "confidence",
    "complete",
    "consensus",
    "quality",
    "support",
    "deviation",
    "uncertainty",
]


def ridge(x, y, penalty=3.0):
    # x and y must already be centered.
    v = np.asarray(x, dtype=np.float64)
    a, b = v.shape
    scale = max(3.0, np.mean(np.sum(v * v, 1)))
    if a <= b:
        gram = v @ v.T
        gram.flat[:: a + 1] += penalty * scale
        u = v.T @ solve(gram, y, assume_a="pos", check_finite=False)
    else:
        gram = v.T @ v
        gram.flat[:: b + 1] += penalty * scale
        u = solve(gram, v.T @ y, assume_a="pos", check_finite=False)
    return u


def summary(bank, group, ctx):
    b = bank.parts
    ids = group.ids
    k = group.slot
    confident = b.confidence[ids, k].mean()
    complete = np.all((b.links[ids] == 0) | (b.ink[ids] > 0), axis=1).mean()
    agree = b.consensus[ids, k].mean()
    weight = ctx.trust[ids, k].mean()
    n = b.occurs[ids[0], k]
    s = group.count
    return np.array(
        [
            s / n,
            confident,
            complete,
            agree,
            weight,
            float(n),
            float(group.values.std(0).mean()),
            np.mean(b.massloss[ids, k]),
        ],
        np.float32,
    )


def principal(x):
    # The right singular directions are compatible Bézier programs.
    if len(x) < 2:
        return np.empty((0, *x.shape[1:]), np.float32), np.empty((len(x), 0), np.float32)
    z = x.reshape(len(x), -1)
    u, s, v = np.linalg.svd(z, full_matrices=False)
    r = min(AXES, int((s > 0.018).sum()))
    a = (s[:r] / np.sqrt(len(z) - 1))[:, None] * v[:r]
    return a.reshape((r, *x.shape[1:])), u[:, :r] * np.sqrt(len(z) - 1)


def shape_window(masks):
    img = masks.astype("float32")
    # Focus prediction on the parts of the design whose shapes move.
    # Do not teach the regression to identify the companion component.
    weights = img.std(0)
    nz = np.flatnonzero(weights.ravel() > 6)
    if len(nz) > BINS:
        idx = np.argsort(-weights.ravel()[nz], kind="stable")[:BINS]
        nz = np.sort(nz[idx])
    return nz, weights.ravel()[nz] ** 0.45


def fit(bank, group, context, guide, valid):
    k = group.slot
    ids = group.ids
    pts = group.values
    mid = pts.mean(0, dtype=np.float64)
    axes, z = principal(pts - mid)
    r = len(axes)
    others = context.training(group).astype(np.float64)
    c = others.mean(0)
    result = dict(
        anchor=group.anchor,
        ends=group.ends,
        center=mid,
        axes=axes,
        context=c,
        context_slope=np.zeros((len(c), r)),
        context_origin=np.zeros(r),
        map_origin=np.zeros(r),
        where=np.empty(0, np.int32),
        map_slope=np.empty((0, r)),
        stats=summary(bank, group, context),
    )
    if r == 0:
        return result
    result["context_slope"] = ridge(others - c, z)
    result["context_origin"] = -(c @ result["context_slope"])
    use = valid[ids]
    if use.sum() < 3:
        return result
    where, weights = shape_window(context.plates[ids[use], k])
    if not len(where):
        return result
    coarse = guide[ids[use]].reshape(-1, WIDTH * WIDTH)[:, where].astype(np.float64) / 255.0
    base = coarse.mean(0)
    x = (coarse - base) * weights
    y = z[use]
    slope = ridge(x, y - y.mean(0), penalty=1.9) * weights[:, None]
    result.update(where=where, map_slope=slope, map_origin=y.mean(0) - base @ slope)
    return result


def compact(rows, folder):
    # A columnar, pickle-free layout with ragged offsets. Hundreds of
    # thousands of small ndarrays would otherwise be stored independently.
    arrays = {}
    for field in rows[0]:
        if field == "context":
            continue
        dtype = dict(ends=np.int16, where=np.int16, anchor=np.uint8).get(field, np.float32)
        vals = [r[field] for r in rows]
        arrays[field + "_ptr"] = np.cumsum([0] + [v.size for v in vals], dtype=np.int64)
        arrays[field] = np.concatenate([v.ravel() for v in vals]).astype(dtype)
        assert np.isfinite(arrays[field]).all()
    path = folder / "parameters.npz"
    np.savez_compressed(path, **arrays)
    return hash_of(path)


def limit(v, radius=3.8):
    length = np.linalg.norm(v)
    return v * (radius / max(radius, length))


class Template:
    def __init__(self, params, g, size, example):
        self.group = int(g)
        self.token, self.slot, self.count, self.rank = map(int, size)
        self.examples = example
        for field in (
            "anchor",
            "ends",
            "center",
            "axes",
            "where",
            "context_origin",
            "context_slope",
            "map_origin",
            "map_slope",
            "stats",
        ):
            a, b = params[field + "_ptr"][g : g + 2]
            setattr(self, field, params[field][a:b])
        self.center = self.center.reshape(-1, 2)
        self.axes = self.axes.reshape(self.rank, len(self.center), 2)
        self.map_slope = self.map_slope.reshape(len(self.where), self.rank)
        if self.rank:
            self.context_slope = self.context_slope.reshape(-1, self.rank)
        self.facts = {k: float(v) for k, v in zip(DETAILS, self.stats, strict=True)}

    def coordinates(self, z):
        if not self.rank:
            return self.center.copy()
        return (self.center + np.einsum("i,ijk->jk", z, self.axes)).astype("float32")

    def paths(self, x):
        first = 0
        rings = []
        for last in self.ends:
            rings.append(reconstruct(x[first:last] / 0.128, self.anchor[first:last]))
            first = last
        return rings

    def predict(self, view, field):
        if not self.rank:
            return np.zeros(0), np.zeros(0)
        c = view @ self.context_slope + self.context_origin
        a = field.ravel()[self.where] @ self.map_slope + self.map_origin if len(self.where) else c
        return limit(c), limit(a)


class Lexicon:
    def __init__(self, root, style):
        self.style = style
        folder = Path(root) / "loop-model" / style
        self.stamp = hash_of(folder / "config.json")
        data = json.loads((folder / "config.json").read_text())
        assert hash_of(folder / "parameters.npz") == data["parameters"]
        assert hash_of(folder / "context.npy") == data["context"]
        assert hash_of(root / "tree/model.safetensors") == data["guide"]
        self.meta = data
        with np.load(folder / "parameters.npz") as z:
            self.arrays = dict(z)
        self.context = np.load(folder / "context.npy")
        self.index = {tuple(k): i for i, k in enumerate(data["entries"]) if k is not None}
        self.keys = {}
        for g, v in enumerate(data["table"]):
            self.keys.setdefault(v[0], []).append(g)
        for k, groups in self.keys.items():
            groups.sort(key=lambda g: -data["table"][g][2])

    @lru_cache(maxsize=800)
    def get(self, g):
        return Template(self.arrays, g, self.meta["table"][g], self.meta["examples"][g])

    def partner(self, tokens, slot):
        ix = list(tokens) + [0] * (3 - len(tokens))
        take = np.array(ix[:slot] + ix[slot + 1 :])
        return self.context[take].reshape(-1)
