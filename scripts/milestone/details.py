"""Independent local diagnostics. These measurements never choose a rendering."""

import csv
import json
import sys
from pathlib import Path

import numpy as np
from plates import planes

SOURCES = ("primary", "standard", "fitted", "selected")
TIPS = ("serif", "hook", "sweep")
AXES = ("h", "v")


def windows(ink, marks, rx, ry):
    i, x, y = marks.T
    return ink[
        i[:, None, None],
        y[:, None, None] + np.arange(-ry, ry + 1)[None, :, None],
        x[:, None, None] + np.arange(-rx, rx + 1),
    ]


def stems(band):
    # At least 9 of 13 longitudinal samples must contain one isolated span.
    width = band.sum(axis=1)
    low = band.argmax(axis=1)
    high = band.shape[1] - 1 - band[:, ::-1, :].argmax(axis=1)
    ok = (
        (width == high - low + 1)
        & (width >= 2)
        & (width <= 22)
        & (low > 0)
        & (high < band.shape[1] - 1)
    )
    count = ok.sum(axis=1)
    centers = (low + high) * 0.5
    mean = (centers * ok).sum(axis=1) / np.maximum(1, count)
    deviation = np.sqrt(
        (((centers - mean[:, None]) ** 2) * ok).sum(axis=1) / np.maximum(1, count)
    )
    return count >= 9, (width * ok).sum(axis=1) / np.maximum(1, count), deviation


def diagnostics(root, n):
    stem = f"{n:03}"
    with (root / "scores" / f"{stem}.csv").open() as f:
        rows = list(csv.DictReader(f))
    marks = json.loads((root / "anchors" / f"{stem}.json").read_text())
    ink = [v >= 128 for v in planes(root, n, SOURCES)]
    result = [{"index": r["index"]} for r in rows]
    assert [r["kage"] for r in rows] == [m[0] for m in marks]
    for tag in (*TIPS, *AXES):
        slots = [
            (i, round(1.28 * x), round(1.28 * y))
            for i, (_, points) in enumerate(marks)
            for k, x, y in points
            if k == tag and 17 <= round(1.28 * x) < 239 and 17 <= round(1.28 * y) < 239
        ]
        coords = np.asarray(slots, dtype=int).reshape(-1, 3)
        if tag in TIPS:
            boxes = [windows(v, coords, 16, 16) for v in ink]
            # Same windows for all modes. Discard landmarks outside reference ink.
            kept = boxes[0].sum((1, 2)) >= 20
            values = {
                name: (
                    (a & boxes[0]).sum((1, 2))
                    / np.maximum(1, (a | boxes[0]).sum((1, 2)))
                )
                for name, a in zip(SOURCES[1:], boxes[1:])
            }
        else:
            parts = [
                stems(
                    windows(v, coords, 6, 17)
                    if tag == "h"
                    else windows(v, coords, 17, 6).transpose(0, 2, 1)
                )
                for v in ink
            ]
            kept = np.logical_and.reduce([p[0] for p in parts])
            values = {
                name + suffix: p[j]
                for name, p in zip(SOURCES, parts)
                for suffix, j in [("_width", 1), ("_drift", 2)]
            }
        which = coords[kept, 0]
        counts = np.bincount(which, minlength=len(rows))
        sums = {
            k: np.bincount(which, weights=v[kept], minlength=len(rows))
            for k, v in values.items()
        }
        for i, r in enumerate(result):
            r[tag + "_count"] = counts[i]
            for k, v in sums.items():
                r[tag + "_" + k] = round(v[i], 6)
    with (root / "local" / f"{stem}.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=result[0])
        w.writeheader()
        w.writerows(result)
    print(n, flush=True)


def run(root, start=0, end=275):
    (root / "local").mkdir(exist_ok=True)
    for i in range(start, end):
        diagnostics(root, i)


if __name__ == "__main__":
    run(Path(sys.argv[1]), *map(int, sys.argv[2:]))
