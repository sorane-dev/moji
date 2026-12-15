"""Fit a support-only width rule and constrain a cubic control polygon.

All measurements of new letters are made on the regular cut. A predicted
width acts on two edges at once, allowing their common centre to move.
"""

from dataclasses import dataclass
import numpy as np
from scipy.sparse import csr_matrix, diags, vstack, hstack
from scipy.spatial import cKDTree

from cut_space import sampling
from cut_motion import outline_info
from elastic_curves import render
from print_data import Face
from stroke_archive import FIELDS
from stroke_section import Slabs, series
from stroke_tasks import REF


def direction(ids, c):
    if ids is None:
        return ""
    tree = ids.one(c)
    return tree[0] if isinstance(tree, tuple) else ""


def rules(src, goal, ids, style, nets, size=256):
    from score_sections import Coefficients

    samples = []
    a, b = (Face(f, n=size) for f in (src, goal))
    for i, c in enumerate(REF):
        op = direction(ids, c)
        x, y = a.draw(c), b.draw(c)
        for axis in (0, 1):
            split = op == "⿰⿱"[axis]
            rows = series(x, y, style, axis, split)
            meta = np.broadcast_to([i, axis, int(split)], (len(rows), 3))
            samples.append(np.hstack([meta, rows], dtype=np.float32))
    data = dict(zip(FIELDS, np.vstack(samples).T, strict=True))
    return tuple(Coefficients(style, j, nets, data) for j in (0, 1))


def scans(image, axis, split):
    src = Slabs.read(image.T if axis else image)
    if not len(src.lo):
        return None
    good, span = src.characterize()
    width = src.hi - src.lo
    keep = good & (width <= 19.0) & (span >= 5.0)
    if not keep.any():
        return None
    runs, opening, _, outer, seam, _ = src.conditions(split)
    values = dict(
        left=src.lo,
        right=src.hi,
        line=(src.y + 0.5) * src.pitch,
        width=width,
        opening=opening,
        runs=runs,
        span=span,
        outer=outer,
        seam=seam,
        ink=np.full(len(src.lo), image.mean() / 255.0),
    )
    return {k: v[keep].astype(np.float32) for k, v in values.items()}


def side(index, axis, m, gradient, ordering):
    # Intersect the moving tangent with a scanline at fixed longitudinal
    # position. Components of each control are interleaved in the solver.
    s = gradient[index]
    a = s[:, axis]
    b = s[:, 1 - axis]
    valid = abs(a) <= 0.34 * abs(b)
    slope = np.divide(a, b, out=np.zeros_like(a), where=abs(b) > 1.0e-6).clip(-0.34, 0.34)
    pull = m[index]
    terms = [pull, diags(-slope) @ pull]
    matrix = hstack(terms[::-1] if axis else terms, format="csr")[:, ordering]
    return matrix, slope, valid


@dataclass
class Constraints:
    difference: csr_matrix
    middle: csr_matrix
    aim: dict
    axes: np.ndarray
    sites: np.ndarray
    width: np.ndarray
    outer: np.ndarray

    def energy(self, method="learn", slide=0.0):
        a = self.difference
        y = self.aim[method]
        b = self.middle
        return a.T @ a + slide * (b.T @ b), a.T @ y[:, 0] + slide * (b.T @ y[:, 1])


def terms(item, op, model, size=256):
    x = item["x"].astype(float)
    order = np.arange(x.size).reshape(2, len(x)).T.ravel()
    ink = render(x, *outline_info(item), n=size)
    m, derivative = sampling(item)
    pos = m @ x
    gradient = derivative @ x
    tree = cKDTree(pos)
    channels = ("body", *model[0].methods)
    diffs = []
    mids = []
    points = []
    aim = {k: [] for k in channels}
    for j, coefficient in enumerate(model):
        s = coefficient.style
        d = scans(ink, j, op == "⿰⿱"[j])
        if d is None:
            continue
        y = d["line"]
        mid = 0.5 * (d["left"] + d["right"])
        slide = s[2 + j] + (mid / 64.0 - 1.0) * s[4 + j]
        advance = s[3 - j] + (y / 64.0 - 1.0) * s[5 - j]

        def mapping(key):
            site = np.column_stack([d[key], y])
            dist, i = tree.query(site[:, ::-1] if j else site)
            matrix, slope, valid = side(i, j, m, gradient, order)
            return matrix, slope, valid & (dist < 0.74)

        a, da, ga = mapping("left")
        b, db, gb = mapping("right")
        ok = ga & gb
        # Keep approximately one equation per em/128 (for either pitch).
        if size > 128:
            ok &= (y % 1.0) < 128.0 / size
        if not ok.any():
            continue
        forecast = coefficient.predict(d)
        for key, z in forecast.items():
            grow = z[:, 0].astype(float)
            shift = z[:, 1].astype(float)
            goal = np.stack(
                [grow - (db - da) * advance, shift + slide - 0.5 * (db + da) * advance], 1
            )
            aim[key].append(goal[ok])
        diffs.append((b - a)[ok])
        mids.append((0.5 * (a + b))[ok])
        points.append(np.column_stack([np.full(len(y), j), mid, y, d["width"], d["outer"]])[ok])
    if not points:
        empty = csr_matrix((0, x.size))
        return Constraints(
            empty,
            empty,
            {k: np.zeros((0, 2)) for k in channels},
            np.zeros(0, int),
            np.zeros((0, 2)),
            np.zeros(0),
            np.zeros(0, bool),
        )
    p = np.vstack(points)
    return Constraints(
        vstack(diffs, format="csr"),
        vstack(mids, format="csr"),
        {k: np.vstack(v) for k, v in aim.items()},
        p[:, 0].astype(int),
        p[:, 1:3],
        p[:, 3],
        p[:, 4].astype(bool),
    )
