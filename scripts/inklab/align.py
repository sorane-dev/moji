"""Learn which adjacent coordinates should remain identical across weights.

Only measure the reliability of equalities on the training portion of a
family. Project the three sets of offsets jointly onto those equalities.
"""

import argparse
import json
from pathlib import Path
import numpy as np

from outline_data import FAMILIES, links
from sources import ROOT


def fit(root):
    table = {}
    for face, name in enumerate(FAMILIES):
        with np.load(root / "outline" / name / "train.npz") as raw:
            p = raw["p"]
            ends = raw["ends"]
        x = p[:, 0].round()
        j = links(ends)[1]
        eq = x == x[j]
        kind = eq[:, 0] + 2 * eq[:, 1].astype("int32")
        record = {}
        for k in (1, 2, 3):
            mask = kind == k
            delta = (p[mask, 1:] - p[j[mask], 1:]) * eq[mask, None, :]
            score = (abs(delta).max(-1) < 0.6).mean(0) if len(delta) else np.zeros(3)
            record[str(k)] = {
                "count": len(delta),
                "rate": score.tolist(),
                "follow": bool(len(delta) >= 50 and min(score) > 0.95),
            }
        table[name] = record
    (root / "outline" / "alignment.json").write_text(json.dumps(table, indent=1) + "\n")
    return table


def labels(n, source, dest):
    # Each axis is a subgraph of cyclic contour adjacency. This also
    # handles chains straddling the closing seam of a contour.
    label = np.arange(n)
    for _ in range(64):
        a, b = label[source], label[dest]
        different = a != b
        if not different.any():
            break
        hi = np.maximum(a, b)[different]
        lo = np.minimum(a, b)[different]
        np.minimum.at(label, hi, lo)
        label = label[label]
    if not (label[source] == label[dest]).all():
        raise ValueError("unresolved constraint group")
    return label


def project(table, face, p, ends, shifts, bound=None):
    """Project the network outputs by orthogonal least squares per equality group."""
    part = table[FAMILIES[face]]
    nxt = links(ends)[1]
    eq = p == p[nxt]
    k = eq[:, 0] + 2 * eq[:, 1].astype("int32")
    good = np.array([False] + [part[str(i)]["follow"] for i in [1, 2, 3]])[k]
    out = shifts.copy()
    for d in (0, 1):
        use = good & eq[:, d]
        if bound is not None:
            limit = np.array([0.60, 0.87, 1.0]) * bound
            use &= (abs(shifts[:, :, d] - shifts[nxt, :, d]) <= limit).all(-1) | (k == 3)
        src = np.flatnonzero(use)
        index = labels(len(p), src, nxt[src])
        count = np.bincount(index, minlength=len(p)).clip(1)
        for z in range(shifts.shape[1]):
            v = np.bincount(index, weights=shifts[:, z, d], minlength=len(p))
            out[:, z, d] = (v / count)[index]
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    print(fit(**vars(parser.parse_args())))
