"""Test for stroke loss, accidental bridges and newly closed counters."""

from __future__ import annotations

import cv2
import freetype as ft
import numpy as np

from noto_parts import check

from ..contacts import checks
from ..spacing.screen import grid, screen
from . import outlines

# x, top, bottom, black runs. Translate the sample line with the glyph. GJ005242
# and GJ005243 have the same upper drawing and differ at the foot of each stem.
BARS = {
    "GJ001820": [(151, 180, 525, 2), (671, 180, 525, 2)],
    "GJ005242": [(252, 595, 968, 1), (736, 595, 968, 1), (470, 534, 964, 4)],
    "GJ005243": [(252, 595, 968, 2), (749, 595, 968, 2), (470, 534, 964, 4)],
    "GJ005488": [(615, 428, 819, 4)],
    "GJ006155": [(245, 418, 930, 6)],
    "GJ006451": [(105, 23, 474, 3)],
    "GJ006628": [(437, 482, 978, 1)],
    "GJ006643": [(327, 0, 328, 4), (300, 466, 924, 5), (653, 466, 924, 5)],
    "GJ006665": [(573, 266, 806, 4), (777, 266, 806, 4)],
    "GJ007850": [(415, 73, 374, 2), (490, 459, 831, 4)],
    "GJ008798": [
        (281, 0, 377, 4),
        (729, 0, 377, 4),
        (520, 382, 972, 6),
        (349, 778, 974, 2),
    ],
}

# Partial transects shared by the GJ original and the proof, plus the minimum
# display size for testing each against a small raster of the proof.
DETAILS = {
    "GJ001820": [("y", 700, 43, 961, 2, 32)],
    "GJ003577": [("y", 312, 39, 950, 4, 32)],
    "GJ004891": [("x", 514, 404, 688, 3, 32)],
    "GJ005242": [("x", 253, 596, 968, 1, 32), ("x", 755, 596, 968, 1, 32)],
    "GJ005243": [("x", 254, 596, 968, 2, 32), ("x", 754, 596, 968, 2, 32)],
    "GJ005410": [("x", 477, 202, 539, 2, 40)],
    "GJ005488": [("x", 620, 435, 822, 4, 32)],
    "GJ006155": [("x", 247, 405, 926, 6, 32), ("y", 660, 530, 849, 3, 96)],
    "GJ006451": [("x", 109, 26, 432, 3, 32)],
    "GJ006628": [("x", 447, 479, 984, 1, 32)],
    "GJ006643": [("x", 332, 10, 322, 4, 32), ("y", 378, 539, 972, 2, 32)],
    "GJ006665": [("x", 555, 313, 848, 4, 48)],
    "GJ007843": [("y", 786, 51, 387, 2, 32)],
    "GJ007850": [("y", 285, 631, 980, 2, 32), ("x", 568, 438, 816, 4, 32)],
    "GJ007864": [("y", 825, 20, 361, 2, 32)],
    "GJ008798": [("x", 256, 23, 380, 4, 32), ("y", 830, 220, 823, 2, 64)],
}


def check_bars(label, mask, size, phase):
    if label not in BARS:
        return
    xs, ys = grid(size, phase, 1)
    for x, start, stop, expected in BARS[label]:
        col = np.argmin(np.abs(xs - x))
        line = mask[(ys >= start) & (ys < stop), col] >= 128
        runs = int(line[0]) + np.count_nonzero(line[1:] & ~line[:-1])
        check(
            runs == expected,
            f"Wrong stroke count in {label} at x={x}, {size}px {phase}",
        )


def verify_outlines(admin, before, after, edits):
    entries = ((label, entry["cp"]) for label, entry in edits.items())
    previous, current = outlines.screen(admin, before, after, entries)
    check(previous.keys() == edits.keys(), "Missing original outline warnings")
    check(not current, f"Unresolved outline warnings: {list(current)}")
    return {"before": previous, "after": current}


def verify_masks(before, after, admin, edits):
    cv2.setNumThreads(1)
    raw = ft.Face(str(admin))
    old, new = (ft.Face(str(path), index=1) for path in (before, after))
    return {
        "outlines": verify_outlines(admin, before, after, edits),
        "contacts": checks.compare(raw, old, new, edits, expected={}),
        "strokes": checks.strokes(raw, old, new, edits, details=DETAILS),
        "screen": screen(old, new, edits, set(edits), probe=check_bars),
        "bars": BARS,
    }
