"""Distinguish 八 from 丷 above 豕 or 天 in the registered arrangements.

Follow the outer edge of the right-hand stroke downwards. A short
horizontal at the head is part of the historical 八 form. When fitted
under a crown, prefer the orientation of the free stroke, since a
horizontal of the preceding component may also enter the window.
"""

from __future__ import annotations

import cv2
import numpy as np

# x range, expected top, maximum height sampled. All at 160 ppem.
RIGHT = {
    "right": (100, 161, 18, 21),
    "wide": (72, 157, 20, 24),
    "left": (37, 81, 18, 21),
    "centre": (74, 114, 18, 19),
    "narrow": (76, 109, 18, 26),
    "after": (108, 162, 48, 21),
    "canopy": (100, 162, 53, 21),
    "high": (99, 162, 76, 18),
    "bottom": (100, 160, 99, 18),
    "cave": (94, 132, 68, 21),
    "open": (94, 134, 71, 20),
    "house": (80, 128, 53, 24),
}
# x centre, y of the top, x and y tolerance.
UNDER = {
    "low": (127, 49, 17, 13),
    "rain": (129, 74, 14, 9),
    "door": (111, 66, 10, 10),
    "below": (60, 92, 10, 9),
}
EXPECTED = {
    f"roof-{k}-{mode}": mode for k in (*RIGHT, *UNDER) for mode in ("eight", "horns")
}
NAMES = {name: "上の二画" for name in EXPECTED}


def slope(ink, region):
    centre, top, dx, dy = UNDER[region]
    _, labels, boxes, _ = cv2.connectedComponentsWithStats(
        ink.astype(np.uint8), connectivity=8
    )
    for ident, (x, y, w, h, area) in enumerate(boxes.tolist()[1:], 1):
        if abs(x + w / 2 - centre) > dx or abs(y - top) > dy:
            continue
        if not (22 <= w <= 76 and 16 <= h <= 60 and 110 <= area <= 880):
            continue
        body = labels[y : y + h, x : x + w] == ident
        d = h // 3
        sign = body[-d:].nonzero()[1].mean() - body[:d].nonzero()[1].mean()
        if sign >= 12 and body.sum(axis=1).max() >= 19:
            return "eight"
    return None


def outer(ink, region):
    x, r, y, h = RIGHT[region]
    edges = []
    widths = []
    for row in ink[y - 7 : y + h + 9, x:r]:
        runs = np.flatnonzero(np.diff(np.r_[False, row, False])).reshape(-1, 2)
        runs = runs[runs[:, 1] - runs[:, 0] >= 2]
        if not len(runs):
            if edges:
                break
            continue
        a, b = runs[-1]
        # Reaching a different stroke or the horizontal underneath.
        if len(edges) >= h or (edges and b - edges[-1] > 6):
            break
        edges.append(int(b))
        widths.append(int(b - a))
    if len(edges) < 6:
        return None
    if max(widths[:10]) >= 23:
        return "eight"
    if (
        np.median(edges[-3:]) - np.median(edges[:3]) >= 4
        and edges[-1] >= max(edges) - 1
    ):
        return "eight"
    if max(edges) - np.mean(edges[-3:]) >= 3:
        return "horns"
    return None


def observe(image, name):
    region = name.split("-")[1]
    measure = outer if region in RIGHT else slope
    a = measure(image >= 100, region)
    return a if a is not None and measure(image >= 152, region) == a else None
