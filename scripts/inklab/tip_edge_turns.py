"""Angle changes on the observed arc, independent of pen knot decisions.

These are exterior turns on 97 samples. A near-collinear curve has a
small angle. These numbers are neither outline curvature in font units
nor the recovery rate of exact tangent discontinuities.
"""

import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from sources import ROOT
from tip_edge_read import read
from tip_matrix import Matrix
from tip_serif import decode
from tip_wide import FONTS


def angle(p, reach):
    u = p[:, reach:-reach] - p[:, : -2 * reach]
    v = p[:, 2 * reach :] - p[:, reach:-reach]
    cs = (u * v).sum(-1) / (np.linalg.norm(u, axis=-1) * np.linalg.norm(v, axis=-1)).clip(0.0001)
    angle = np.rad2deg(np.arccos(cs.clip(-1.0, 1.0)))
    return np.pad(angle, ((0, 0), (reach, reach)))


def corner(p, k):
    # Max turn within two sample steps of the exposed corner.
    # Look from two sides, on a short and a longer arc.
    x, y = p.transpose(2, 0, 1)
    lo = x - y * 0.37
    hi = x + y * 0.37
    if k == 0:
        lo = x * 0.12 - y
    if k == 3:
        lo = y + 0.12 * x
        hi = x + 0.25 * y
    ids = np.arange(len(p))
    a = angle(p, 2)
    wide = angle(p, 5)

    def observed(q):
        j = q.argmax(1)
        f = (j[:, None] + np.arange(-2, 3)).clip(0, 96)
        return ((a[ids[:, None], f].max(1)), (wide[ids[:, None], f].max(1)))

    values = np.stack((*observed(lo), *observed(hi)), axis=1)
    return values


def report(root, folder, names, base="column"):
    m = Matrix(root)
    log = {}
    for name in names:
        d = read(root / "nibs/edge", name)
        q = read(root / "nibs/press" / base, name + "-ends")
        rows = read(root / "nibs/press" / folder, name + "-ends")
        assert np.array_equal(d["tags"], q["tags"])
        assert np.array_equal(rows["tags"], q["tags"])
        assert np.array_equal(rows["ref"], q["ref"])
        log[name] = []
        for k in range(4):
            s = d["kind"] == k
            z = decode(m, d["old"][s], d["f"][s])
            goals = corner(q["ref"][s], k)
            values = {}
            for key, p in [
                ("pen", q["old"][s]),
                ("weightedRaw", z),
                ("weighted", q["now"][s]),
                ("ref", q["ref"][s]),
                ("proposal", rows["now"][s]),
            ]:
                a = corner(p, k)
                values[key] = {
                    "median": np.median(a, axis=0).round(4).tolist(),
                    "abs": np.mean(abs(a - goals), axis=0).round(4).tolist(),
                    "mean": round(float(np.mean(abs(a - goals))), 5),
                }
            print(name, k, *(round(row["mean"], 2) for row in values.values()))
            log[name].append(values)
    return log


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dest", default="column")
    p.add_argument("--out", type=Path)
    o = p.parse_args()
    log = report(o.root, o.dest, [a for a, b in FONTS[:4]])
    if o.out:
        o.out.write_text(json.dumps(log, indent=1, allow_nan=False) + "\n")
