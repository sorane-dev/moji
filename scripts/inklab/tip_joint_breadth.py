"""Compare the change in breadth along an outgoing stroke.

Measure ink crossings at four stations. The width is the sum, not the
bounding box of disjoint black intervals. A flare can be intentional,
especially at the end of a right sweep. Report error relative to print.
"""

import json
from pathlib import Path
from argparse import ArgumentParser
import numpy as np
from sources import ROOT
from tip_edge_read import read
from tip_wide import FONTS

STATIONS = [0.12, 0.33, 0.52, 0.70]


def widths(p):
    x, y = p.transpose(2, 0, 1)
    low = x[:, :-1]
    high = x[:, 1:]
    delta = high - low
    peak = x.max(1, keepdims=True)
    trajectory = []
    for s in STATIONS:
        a = peak * s
        sign = (high > a).astype(int) - (low > a).astype(int)
        k = (a - low) / np.where(sign, delta, 1.0)
        ink = (y[:, :-1] + k * np.diff(y, axis=1)) * sign
        trajectory.append(ink.sum(1))
    return np.stack(trajectory, 1).clip(0.0)


def measure(x, target):
    a, b = widths(x), widths(target)
    contrast = a[:, 1:] - a[:, :1]
    diff = contrast - b[:, 1:] + b[:, :1]
    return np.c_[
        abs(a - b).mean(1),
        abs(diff).mean(1),
        contrast.max(1),
        contrast.max(1) > 24,
        abs(a[:, 3] - b[:, 3]),
    ]


def compare(root, methods):
    result = {}
    for name, _ in FONTS[:4]:
        cases = [read(root / "nibs/press" / m, name + "-ends") for m in methods]
        ref = cases[0]
        assert all(
            np.array_equal(c["tags"], ref["tags"]) and np.array_equal(c["ref"], ref["ref"])
            for c in cases
        )
        result[name] = {}
        for k in [1, 2]:
            s = ref["tags"][:, 2] == k
            normal = ref["ref"][s]
            series = {
                "reference": normal,
                "practice": ref["old"][s],
                **{m: c["now"][s] for m, c in zip(methods, cases)},
            }
            means = {m: measure(p, normal).mean(0).round(6) for m, p in series.items()}
            print(name, k, *(m + ":" + str(v[:4].round(3)) for m, v in means.items()), flush=True)
            result[name][k] = {m: v.tolist() for m, v in means.items()}
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--methods", nargs="+", default=["column"])
    p.add_argument("--out", type=Path)
    o = p.parse_args()
    faces = compare(o.root, o.methods)
    item = dict(
        stations=STATIONS, fields=["width", "change", "maxGrowth", "over24", "last"], faces=faces
    )
    if o.out:
        o.out.write_text(json.dumps(item, indent=1, allow_nan=False) + "\n")
