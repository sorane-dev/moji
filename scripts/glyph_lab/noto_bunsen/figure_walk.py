"""One and two dots of 辶 inside a compound, measured on the final font.

A full-size 辶 is covered by figure_checks.dots. For an embedded 辶,
look in a specified band for the upper mark and then relative to it for
the lower one. In particular, strokes of 言 on the left do not count.
"""

from __future__ import annotations

import cv2
import numpy as np

# Centre of first dot, y of its top edge, x/y tolerance, y interval to the next.
LOCATIONS = {
    "side": (70, 21, 21, 14, 18, 40),
    "tucked": (90, 21, 17, 12, 19, 41),
    "inside": (68, 47, 16, 13, 17, 34),
    "under": (33, 49, 16, 13, 17, 34),
    "roof": (64, 52, 17, 13, 16, 30),
    "high": (34, 57, 16, 17, 16, 34),
    "middle": (62, 18, 12, 10, 11, 26),
    "beneath": (72, 75, 12, 10, 11, 27),
    "frame": (51, 69, 12, 10, 11, 26),
    "short": (34, 21, 16, 14, 12, 31),
    "base": (62, 85, 14, 12, 11, 26),
    "edge": (32, 22, 14, 10, 19, 42),
    "foot": (34, 75, 17, 11, 11, 28),
    "gate": (88, 66, 16, 12, 10, 27),
    "above": (34, 18, 18, 10, 12, 29),
    "start": (31, 22, 15, 10, 19, 42),
}
EXPECTED = {f"walk-{place}-{n}": str(n) for place in LOCATIONS for n in (1, 2)}
NAMES = {name: "しんにょう" for name in EXPECTED}


def marks(image, threshold):
    _, ids, boxes, _ = cv2.connectedComponentsWithStats(
        (image >= threshold).astype(np.uint8), connectivity=8
    )
    out = []
    for k, (x, y, w, h, v) in enumerate(boxes.tolist()[1:], 1):
        if not (7 <= h <= 37 and 7 <= w <= 38 and 44 <= v <= 479 and y < 107):
            continue
        # Compare horizontal centres in two distinct slices. This removes
        # the short horizontal strokes and leftward hooks beside the dots.
        mask = ids[y : y + h, x : x + w] == k
        d = h // 3
        slope = mask[-d:].nonzero()[1].mean() - mask[:d].nonzero()[1].mean()
        if slope >= 3.0:
            out.append((x, y, w, h))
    return sorted(out, key=lambda a: a[1])


def tucked(image, blobs, threshold):
    """In 隨 the top dot may run into the bar of 左.

    Find the lower dot, then follow the left edge of the upper stroke.
    Look for ink that moves down and right above the bar. Only accept
    a positive measurement, as joined strokes can hide either mark.
    """
    lower = [m for m in blobs if 70 <= m[0] <= 94 and 44 <= m[1] <= 60]
    if len(lower) != 1:
        return None
    x = lower[0][0]
    ink = image >= threshold
    starts = []
    for y in range(23, 39):
        # Only consider a stroke starting here, not the end of 阝.
        row = ink[y, x : x + 22]
        edges = np.flatnonzero(row[1:] & ~row[:-1]) + 1
        values = edges[(edges >= 3) & (edges <= 19)]
        if len(values):
            starts.append(int(values[0]))
    if len(starts) < 12:
        return None
    xs = np.array(starts)
    rise = np.median(xs[-4:]) - np.median(xs[:4])
    if 3 <= rise <= 12 and np.all(np.abs(np.diff(xs)) <= 3):
        return "2"
    return None


def count(image, region, threshold):
    x, y, dx, dy, lo, hi = LOCATIONS[region]
    # In the narrow space between a pair of 阜 and in 遬 the serif of
    # the adjacent component can touch one of the marks. Exclude the
    # adjacent strokes before testing for the two sloping components.
    if region == "edge":
        image = image.copy()
        image[:, 46:] = 0
    if region == "middle":
        image = image.copy()
        image[:, :53] = 0
        image[:, 70:] = 0
    blobs = marks(image, threshold)
    if region == "tucked":
        return tucked(image, blobs, threshold)
    candidates = [
        m for m in blobs if abs(m[0] + m[2] / 2 - x) < dx and y - dy <= m[1] < y + dy
    ]
    if not candidates:
        return None
    x0, y0, _w, h = min(
        candidates, key=lambda m: abs(x - m[0] - m[2] / 2) + abs(m[1] - y)
    )
    others = [
        m
        for m in blobs
        if y0 + lo <= m[1] <= y0 + hi
        and x0 - 14 <= m[0] <= x0 + 6
        and m[1] >= y0 + h - 5
    ]
    if len(others) > 1:
        return None
    return str(len(others) + 1)


def observe(image, name):
    region = name.split("-")[1]
    n = count(image, region, 100)
    return n if n is not None and count(image, region, 155) == n else None
