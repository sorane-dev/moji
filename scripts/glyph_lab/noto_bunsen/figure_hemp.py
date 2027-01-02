"""Distinguish the six strokes of 𣏟 from two branching 木 in an MJ figure.

Use only coarse regions on the standard proof. When six segments cross
a scanline, check how those strokes connect to each other in two dimensions.
Between the two long stems the shorter strokes of 𣏟 usually stand on
their own. Each 木 normally has all its branches joined to one stem.
"""

import cv2
import numpy as np

REGIONS = {
    "wide": (8, 158),
    "left": (16, 108),
    "middle": (32, 158),
    "inner": (52, 158),
    "right": (71, 159),
}
EXPECTED = {
    f"hemp-{area}-{y}-{form}": form
    for area in REGIONS
    for y in range(56, 145, 8)
    for form in ("stems", "trees")
}
NAMES = {key: "𣏟と林" for key in EXPECTED}


def segments(row):
    edges = np.flatnonzero(np.diff(np.pad(row.astype(np.int8), 1)))
    return [(int(a), int(b) - 1) for a, b in edges.reshape(-1, 2) if b - a >= 3]


def detect(ink, area, y):
    l, r = REGIONS[area]
    _, labels, boxes, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    separate = together = 0
    for row in range(y - 18, y + 19):
        runs = [(l - 5 + a, l - 5 + b) for a, b in segments(ink[row, l - 5 : r + 6])]
        stems = trees = False
        for k in range(len(runs) - 5):
            group = runs[k : k + 6]
            if (
                group[0][0] > l + 21
                or group[-1][1] < r - 29
                or max(b - a for a, b in group) > 28
            ):
                continue
            centers = [(a + b) // 2 for a, b in group]
            distances = np.diff(centers)
            if distances.min() < 5 or distances.max() > 40:
                continue
            parts = set(labels[row, centers].tolist())
            # A third piece might instead be a neighbouring radical. Require
            # a short stroke near this row before counting such evidence.
            if len(parts) >= 4 or (
                len(parts) == 3
                and any(
                    h > 5 and w <= 40 and row - top <= 30 and top >= y - 33
                    for _, top, w, h, _ in boxes[sorted(parts)]
                )
            ):
                stems = True
            if len(parts) <= 2:
                trees = True
        separate += stems
        together += trees and not stems
    if separate >= 3:
        return "stems"
    if not separate and together >= 3:
        return "trees"
    return None


def observe(image, name):
    _, area, y, _ = name.split("-")
    a = detect(image >= 100, area, int(y))
    return a if a and a == detect(image >= 150, area, int(y)) else None
