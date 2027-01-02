"""Screen proof impressions for missing or surplus strokes, never generate glyphs.

Use only after the two fonts have been finalized. Proportions and ink weight
vary between families, so compare ink boxes for the measurements and return
the suggested inspection area in the original em for the three-way viewer.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from bunsen_gothic.gothic_quality import render
from noto_parts import check

EM = 160
PAD = 40
SIDE = 112
EDGE = 4
THRESHOLD = 116


@dataclass
class Print:
    box: tuple[int, int, int, int]
    ink: np.ndarray
    distance: np.ndarray
    runs: tuple[np.ndarray, np.ndarray]
    space: list
    mass: int


def raster(face, gid):
    return render(face, gid, EM, pad=PAD, baseline=round(0.88 * EM))


def impression(bitmap):
    box = cv2.boundingRect((bitmap >= THRESHOLD).astype(np.uint8))
    x, y, w, h = box
    check(w > 0 and h > 0, "Missing ink in registered character")
    core = cv2.resize(
        bitmap[y : y + h, x : x + w], (SIDE, SIDE), interpolation=cv2.INTER_AREA
    )
    mask = cv2.copyMakeBorder(
        core, EDGE, EDGE, EDGE, EDGE, cv2.BORDER_CONSTANT, value=0
    )
    ink = (mask >= THRESHOLD).astype(np.uint8)
    distance = cv2.distanceTransform(1 - ink, cv2.DIST_L2, 5)
    runs = tuple(
        cv2.reduce(
            ((ink[1:] > ink[:-1]) if axis == 0 else (ink[:, 1:] > ink[:, :-1])).astype(
                np.uint8
            ),
            axis,
            cv2.REDUCE_SUM,
            dtype=cv2.CV_32F,
        ).reshape(-1, 1)
        for axis in range(2)
    )
    _, _, stats, centres = cv2.connectedComponentsWithStats(1 - ink, connectivity=4)
    # Ignore the exterior, tiny pinholes and the two darkest edge pixels.
    spaces = [
        (round(float(pt[0]), 2), round(float(pt[1]), 2), int(area))
        for pt, area in zip(centres[2:], stats[2:, 4], strict=True)
        if area >= 20
    ]
    return Print(box, ink, distance, runs, spaces, cv2.countNonZero(ink))


def difference(a, b):
    # Measure how far a consecutive area of ink extends into empty space.
    # A whole absent stroke is more important than a single finial.
    d = cv2.multiply(a.ink, b.distance, dtype=cv2.CV_32F)
    total = float(cv2.sumElems(d)[0]) / a.mass
    high = float(cv2.minMaxLoc(d)[1])
    n, labels, stats, _ = cv2.connectedComponentsWithStats(
        (d >= 5).astype(np.uint8), connectivity=8
    )
    if n <= 1:
        return total, high, 0, 0, 0, (EDGE, EDGE, 0, 0)
    ix = 1 + int(stats[1:, 4].argmax())
    x, y, w, h, area = map(int, stats[ix])
    mass = cv2.countNonZero((d >= 5).astype(np.uint8))
    strain = max(0.0, float(cv2.mean(d, (labels == ix).astype(np.uint8))[0]) - 4) * area
    return total, high, area, mass, strain, (x, y, w, h)


def deficit(src, dst):
    # Count transitions through ink in both directions. Allow the other
    # font to move a slice by +/- 4 pixels to tolerate optical correction.
    lower = cv2.dilate(dst, np.ones((9, 1), np.uint8))
    gap = np.maximum(0, src - lower)
    return int(gap.sum()), round(float(cv2.blur(gap, (1, 17)).max()), 3)


def measure(a, b):
    out = difference(a, b)
    inside = difference(b, a)
    scans = [
        deficit(x, y)
        for i in range(2)
        for x, y in ((a.runs[i], b.runs[i]), (b.runs[i], a.runs[i]))
    ]
    rect = out[5] if out[4] >= inside[4] else inside[5]
    return [
        *(round(x, 3) for item in (out, inside) for x in item[:5]),
        *(x for item in scans for x in item),
        len(a.space),
        len(b.space),
        sum(x[2] >= 80 for x in a.space),
        sum(x[2] >= 80 for x in b.space),
        a.mass,
        b.mass,
        *rect,
    ]


FIELDS = (
    "mean_missing",
    "far_missing",
    "area_missing",
    "total_missing",
    "depth_missing",
    "mean_surplus",
    "far_surplus",
    "area_surplus",
    "total_surplus",
    "depth_surplus",
    "horizontal_short",
    "horizontal_short_peak",
    "horizontal_extra",
    "horizontal_extra_peak",
    "vertical_short",
    "vertical_short_peak",
    "vertical_extra",
    "vertical_extra_peak",
    "holes_ref",
    "holes_ofl",
    "large_ref",
    "large_ofl",
    "ink_ref",
    "ink_ofl",
    "x",
    "y",
    "w",
    "h",
)
