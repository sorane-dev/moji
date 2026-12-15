"""Learn approximate additive complexity from complete training outlines.

No strokes, component crops, order, or outline assignments are used.
A letter gives noisy equations for the sum of its subtrees. Standalone
drawings contribute additional observations. Crossing and sharing lines
make these approximate constraints. Keep the spread as well as the mean.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve

from elastic_curves import polygon
from ids_tree import parse, write
from loop_data import Loops
from pieces_data import STYLES
from sources import ROOT, hash_of
from tree_data import Corpus
from tree_ridge import Vocabulary


def winding(x, first):
    y = np.roll(x, -1, axis=0)
    last = np.r_[first[1:] - 1, len(x) - 1]
    y[last] = x[first]
    area = np.add.reduceat(x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0], first)
    # Noto CJK CFF uses negative signed area for an outside in y-down units.
    return area < 0


def value(paths):
    x, tags, ends, start, *_ = polygon(paths)
    outer = winding(x, start)
    return np.array([len(x), (tags == 1).sum(), outer.sum(), (~outer).sum()], float)


def observed(g):
    u = g.loop[g.glyph]
    anchors = np.add.reduceat(g.anchor, u[:-1])
    outer = winding(g.coords.astype(np.int32), g.loop[:-1])
    solid = np.add.reduceat(outer, g.glyph[:-1])
    # np.add.reduceat on boolean and uint8 inputs may promote to uint64.
    return np.column_stack(
        [np.diff(u), anchors, solid, np.diff(g.glyph) - solid.astype(int)]
    ).astype(float)


def equations(v):
    tags = sorted(v.peers)
    index = {x: i for i, x in enumerate(tags)}
    known = np.array([v.known(parse(x)) for x in tags], int)
    lhs = []
    rhs = []
    operators = []
    weight = []
    for rows in v.layouts.values():
        for i in rows:
            op, children = v.forms[i]
            ids = [index[write(child)] for child in children]
            lhs.extend((len(rhs), j) for j in ids)
            rhs.append(i)
            operators.append(op)
            weight.append(1.0 if op in "⿰⿲⿱⿳" else 0.64 if op != "⿻" else 0.28)
    for j, i in enumerate(known):
        if i < 0:
            continue
        lhs.append((len(rhs), j))
        rhs.append(i)
        operators.append("")
        weight.append(3.2)
    row, col = np.array(lhs).T
    x = sparse.csr_matrix((np.ones(len(col)), (row, col)), shape=(len(rhs), len(tags)))
    return tags, x, np.array(rhs), np.array(weight), known, np.array(operators)


def fit(x, y, weight, cycles=7):
    # Huber reweighting. A negative fitted value signals an equation with
    # coincident outlines, and cannot mean a negative number of points.
    center = np.array([7.0, 5.0, 0.0, 0.0])
    spread = np.array([5.0, 3.0, 0.52, 0.64])
    global_prior = np.maximum(np.median(y, axis=0) * 0.5, center)
    damp = 0.018
    eye = sparse.eye(x.shape[1], format="csc") * damp
    w = weight.copy()
    ox = x.T.tocsr()
    for iteration in range(cycles):
        wt = ox.multiply(w[None, :]).tocsr()
        m = spsolve((wt @ x).tocsc() + eye, wt @ y + damp * global_prior)
        m = np.maximum(m, [3.0, 3.0, 0.0, 0.0])
        err = (x @ m - y) / (spread + 0.064 * y)
        robust = np.sqrt(np.mean(err**2, 1))
        w = weight / np.maximum(1.0, robust / 1.25)
    mass = ox @ w
    residual = (ox @ (abs(x @ m - y) * w[:, None])) / np.maximum(0.001, mass[:, None])
    return m, mass, residual


def train(root, style, reg=None, corpus=None):
    c = corpus or Corpus(root)
    v = reg or Vocabulary(c.rows["train"])
    g = Loops(root, style, c)
    points = observed(g)
    for i in range(0, len(v.records), 93):
        assert np.array_equal(points[i], value(g.paths(g.ids(i))))
    tags, x, ids, w, known, op = equations(v)
    values = points[ids]
    # Check the sum on an internal fold, with its own unigrams withheld
    # whenever the corresponding training drawing belongs to that fold.
    fold = (ids * 6361 + 71) % 23 == 0
    m, mass, _ = fit(x[~fold], values[~fold], w[~fold])
    inside = (op != "") & fold & (x @ (mass < 0.25).astype(float) == 0)
    diff = np.abs(x[inside] @ m - values[inside])
    test = dict(
        n=int(inside.sum()),
        mean=diff.mean(0).tolist(),
        median=np.median(diff, 0).tolist(),
        p90=np.quantile(diff, 0.90, axis=0).tolist(),
    )
    m, mass, residual = fit(x, values, w)
    one = np.where((known >= 0)[:, None], points[known], 0.0)
    group = root / "loop-totals"
    group.mkdir(exist_ok=True, parents=True)
    path = group / (style + ".npz")
    np.savez_compressed(path, keys=np.array(tags), mean=m, mass=mass, residual=residual, whole=one)
    meta = dict(
        style=style,
        corpus=c.version,
        source=g.stamp,
        test=test,
        n=len(m),
        observations=len(ids),
        sha=hash_of(path),
    )
    path.with_suffix(".json").write_text(json.dumps(meta, indent=1) + "\n")
    print(style, test, len(m), len(ids), flush=True)


class Totals:
    def __init__(self, root, lib):
        path = root / "loop-totals" / (lib.book.style + ".npz")
        meta = json.loads(path.with_suffix(".json").read_text())
        assert hash_of(path) == meta["sha"] and lib.loops.stamp == meta["source"]
        with np.load(path) as z:
            self.names = {x: j for j, x in enumerate(z["keys"])}
            self.mean = z["mean"]
            self.mass = z["mass"]
            self.residual = z["residual"]
            self.whole = z["whole"]

    def guess(self, key):
        ix = self.names.get(key)
        if ix is None:
            return None
        return self.mean[ix], float(self.mass[ix]), self.residual[ix], self.whole[ix]


def mismatch(t, paths):
    if t is None:
        return 0.0, None
    mean, weight, dev, whole = t
    seen = value(paths)
    # A counter can merge without any of its corner points going away.
    # Tolerate isolated differences and prefer a *consistent* change in
    # point and anchor counts to a shift in a single statistic.
    units = np.array([3.6, 2.25, 0.65, 0.54]) + 0.085 * mean + 0.68 * dev
    distance = np.maximum(0.0, np.abs(mean - seen) / units - 0.72)
    if whole[0]:
        direct = np.maximum(0.0, np.abs(whole - seen) / units - 0.76)
        distance = np.minimum(distance, direct)
    excess = float(distance @ np.array([0.55, 0.34, 0.15, 0.25]))
    trust = min(1.0, 0.28 + weight / 3.9)
    penalty = trust * min(2400.0, 170.0 * excess + 43.0 * excess**2)
    report = dict(
        observed=seen.astype(int).tolist(),
        expected=mean.round(2).tolist(),
        confidence=round(trust, 3),
        penalty=round(penalty, 3),
    )
    return penalty, report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", choices=STYLES)
    a = p.parse_args()
    for style in [a.style] if a.style else STYLES:
        train(a.root, style)
