"""Small-size rendering, measured against each glyph's own unhinted 128 px.

A white region here is an enclosed 4-connected component at alpha below
128. It can vanish or appear at a threshold without a real contour change.
"""

import argparse
from pathlib import Path

import freetype as ft
import numpy as np
from arc_build import COUNTS, GROUPS, SOURCE
from arc_review import VISIBLE, WEIGHTS
from fit_roster import require
from pan_plan import digest, store

MODES = ("none", "normal", "light", "default")
SIZES = (12, 16, 24, 32, 48)
RECORD = np.dtype([("ink", "<u4"), ("dark", "<u2"), ("spaces", "u1"), ("peak", "u1")])


def grid(path, idx):
    data = np.fromfile(path, RECORD)
    n = COUNTS[idx]
    samples = 1 + len(SIZES) * len(MODES)
    require(data.size == len(WEIGHTS) * n * samples, "incomplete screen data")
    data = data.reshape(len(WEIGHTS), samples, n)
    active = data[1, 0]["ink"] > 0
    active[0] = False
    require(active.sum() == VISIBLE[idx], "screen population")
    return data[:, :, active]


def stats(data):
    ref = data[:, 0]
    require(np.all(ref["ink"] > 0), "empty baseline")
    answer = {}
    for j, px in enumerate(SIZES):
        modes = {}
        for k, mode in enumerate(MODES):
            x = data[:, 1 + len(MODES) * j + k]
            ink = x["ink"].astype(float)
            delta = x["spaces"].astype(int) - ref["spaces"]
            by_weight = {}
            for a, w in enumerate(WEIGHTS):
                d = delta[a]
                by_weight[w] = dict(
                    fewer=int((d < 0).sum()),
                    more=int((d > 0).sum()),
                    counter_mae=float(abs(d).mean()),
                    faint=int((x[a]["dark"] == 0).sum()),
                    blank=int((x[a]["ink"] == 0).sum()),
                    relative_ink=float(ink[a].sum() / ref[a]["ink"].sum() * (128 / px) ** 2),
                )
            modes[mode] = dict(
                by_weight=by_weight,
                ink_drop_over_2pct=int((np.diff(ink, axis=0) < -0.02 * ink[:-1]).any(0).sum()),
            )
        answer[px] = modes
    return dict(visible=len(ref[0]), sizes=answer)


def report(folder, style):
    file = folder / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
    qa = folder / "qa"
    result = dict(
        style=style,
        sha256=digest(file),
        freetype=".".join(map(str, ft.version())),
        weights=WEIGHTS,
        baseline=128,
        sizes=SIZES,
        modes=MODES,
        faces={},
    )
    groups = []
    for idx, g in enumerate(GROUPS):
        path = qa / (g + "-screen.bin")
        data = grid(path, idx)
        groups.append(data)
        result["faces"][g] = dict(stats(data), data=digest(path))
    result["all"] = stats(np.concatenate(groups, axis=2))
    store(qa / "screen.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("style", choices=SOURCE)
    report(**vars(parser.parse_args()))
