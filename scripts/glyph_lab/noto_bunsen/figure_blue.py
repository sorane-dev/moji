"""Distinguish the paired counters in 靑 and 青.

Measure the arrangement of the two enclosed spaces. In 靑 a short
vertical separates the left and right spaces. In 青 two cross strokes
form stacked spaces. The anchor identifies the component within a glyph.
"""

from collections import Counter
from itertools import combinations

import cv2
import numpy as np


def pairs(mask):
    boxes = cv2.connectedComponentsWithStats((~mask).astype(np.uint8))[2]
    cells = [
        (x, y, w, h)
        for x, y, w, h, n in boxes.tolist()[1:]
        if x and y and n >= 0.80 * w * h and w >= 5 and h >= 4
    ]
    for p, q in combinations(cells, 2):
        (x, y, w, h), (a, b, c, d) = sorted((p, q))
        if (
            abs(y - b) <= 3
            and abs(h - d) <= 3
            and 0.56 * w <= c <= 1.76 * w
            and 2 <= a - x - w <= 17
        ):
            yield (x + a + c) * 0.5, (y + b) * 0.5, "post"
        (x, y, w, h), (a, b, c, d) = sorted((p, q), key=lambda r: r[1])
        if (
            abs(x - a) <= 4
            and abs(x + w - a - c) <= 4
            and 0.52 * h <= d <= 2 * h
            and 1 <= b - y - h <= 10
        ):
            yield (x + a) * 0.5 + (w + c) * 0.25, y, "bars"


def mark(mask, location):
    u, v = location
    options = [
        (abs(x - u) + 1.2 * abs(y - v), shape)
        for x, y, shape in pairs(mask)
        if abs(x - u) < 21 and abs(y - v) < 19
    ]
    if not options:
        return None
    return min(options)[1]


def read(image, location):
    votes = Counter(mark(image >= k, location) for k in (88, 120, 157))
    res, count = votes.most_common(1)[0]
    return res if count >= 2 else None


LOCATIONS = {
    f"blue-{x}-{y}-{shape}": (x, y)
    for x in range(32, 145, 16)
    for y in range(32, 145, 16)
    for shape in ("post", "bars")
}
EXPECTED = {k: k.rsplit("-", 1)[1] for k in LOCATIONS}
NAMES = {k: "青と靑の下部" for k in LOCATIONS}


def observe(image, name):
    return read(image, LOCATIONS[name])
