"""Estimate a monotone weight progression from training glyphs only.

Only scalar ratios are stored. In particular the requested static glyph does
not carry an avar/gvar table. The intermediate test weights are not sampled.
"""

from pathlib import Path
import argparse
import json
import numpy as np
from fontTools.ttLib import TTFont

from sources import ROOT, fonts
from outline_data import FAMILIES, weight_set, get_points

PROBES = [200, 250, 300, 350, 400, 450, 500, 600, 650, 700, 750, 800, 850, 900]
KNOTS = [200, 400, 700, 900]


def axis_map(root, i):
    name = FAMILIES[i]
    with np.load(root / "outline" / name / "train.npz") as db:
        codes = np.random.default_rng(5003 + i).choice(db["codes"], 24, replace=False)
    with TTFont(fonts(root)[name + "[wght]"]) as f:
        cmap = f.getBestCmap()
        v = {}
        for w in PROBES:
            gs = weight_set(f, w)
            v[w] = np.concatenate([get_points(gs, cmap[c], 1000)[0] for c in codes])
    knots = {}
    for a, b in zip(KNOTS, KNOTS[1:]):
        direction = v[b] - v[a]
        for w in PROBES:
            if a <= w <= b:
                gain = np.sum(direction * (v[w] - v[a])) / np.sum(direction**2)
                knots[w] = round(float(a + (b - a) * gain), 4)
    assert sorted(knots.values()) == list(knots.values())
    return dict(samples=codes.tolist(), knots=list(knots.items()))


def to_axis(w):
    return (w - 400) / (200 if w < 400 else 500)


def mapped_weight(knots, w):
    return float(np.interp(w, *np.asarray(knots).T)) if knots is not None else w


def attach(font, knots):
    from fontTools.ttLib import newTable

    avar = font["avar"] = newTable("avar")
    avar.majorVersion = 1
    avar.minorVersion = 0
    avar.segments = {"wght": {to_axis(a): to_axis(b) for a, b in knots}}


def calibrate(root):
    data = {}
    for i, family in enumerate(FAMILIES):
        data[family] = axis_map(root, i)
        print(family, "550 ->", mapped_weight(data[family]["knots"], 550))
    (root / "outline/axis.json").write_text(json.dumps(data, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    calibrate(p.parse_args().root)
