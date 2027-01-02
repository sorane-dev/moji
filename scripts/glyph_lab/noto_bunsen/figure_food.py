"""Read the two independent distinguishing strokes of 食 and left-hand 飠.

Start from the two stacked counters in the left half of a 160 ppem
proof. Their widths change with the complexity of the opposite side.
A horizontal at the top does not imply a pair of horizontals at the
bottom. In particular 餧, 飭 and 𮩁 have figures with a rising foot.
"""

from __future__ import annotations

import cv2
import numpy as np

HEADS = {"food-top-bar": "bar", "food-top-post": "post"}
FEET = {"food-base-bars": "bars", "food-base-rise": "rise"}
# Expected centre column, bounds on top edge of 日, horizontal tolerance.
AREAS = {
    "left": (52, 40, 103, 21),
    "lowleft": (52, 88, 117, 23),
    "right": (108, 51, 112, 21),
    "above": (83, 35, 75, 21),
    "centre": (84, 53, 103, 30),
    "lower": (84, 78, 132, 18),
}
STACKED = {f"meal-{where}-{kind}": kind for where in AREAS for kind in ("bar", "post")}
EXPECTED = HEADS | FEET | STACKED
NAMES = (
    {name: "食偏の頭" for name in HEADS}
    | {name: "食偏の下部" for name in FEET}
    | {name: "食の頭" for name in STACKED}
)


def stacked(ink, where):
    """Small 日 counters can be just three pixels high under a second radical."""
    column, a, b, delta = AREAS[where]
    stats = cv2.connectedComponentsWithStats((~ink).astype(np.uint8))[2]
    boxes = [
        (x, y, x + w, y + h)
        for x, y, w, h, n in stats.tolist()
        if 10 < x < 119
        and 7 <= w <= 83
        and 3 <= h <= 31
        and 29 < y < 140
        and n >= w * h * 0.85
    ]
    choices = []
    for l, y, r, bottom in boxes:
        distance = abs((l + r) // 2 - column)
        if not a < y < b or distance >= delta or (where == "lower" and r - l < 37):
            continue
        for u, t, v, end in boxes:
            if (
                1 < t - bottom <= 9
                and abs(l - u) <= 4
                and abs(r - v) <= 4
                and abs((bottom - y) - (end - t)) < 6
            ):
                choices.append((distance, y, l, r, end))
    if not choices:
        return None
    _, y, l, r, end = min(choices)
    x = (l + r) // 2
    # Scale both tests to the available space at the top of this 食.
    depth = max(7, min(15, round((end - y) * 0.58)))
    middle = ink[y - depth - 5 : y - 5, x - 5 : x + 5].sum(axis=1)
    if (
        middle[-max(3, depth // 3) :].min() >= 5
        and middle[-max(3, round(depth * 0.7)) :].min() >= 4
    ):
        return "post"
    width = max(6, (r - l) // 5)
    if ink[y - depth - 10 : y - 6, x - width : x + width].mean(axis=1).max() >= 0.85:
        return "bar"
    return None


def window(ink):
    """Locate a pair of near-rectangular white counters with aligned sides."""
    stats = cv2.connectedComponentsWithStats((~ink).astype(np.uint8))[2]
    boxes = [
        (x, y, x + w, y + h)
        for x, y, w, h, n in stats.tolist()
        if 18 <= x <= 51
        and 5 <= w < 47
        and x + w <= 78
        and 6 < h < 26
        and 55 < y < 98
        and n >= w * h * 0.89
    ]
    pairs = [
        (x, y, r, bottom)
        for x, y, r, b in boxes
        for x2, y2, r2, bottom in boxes
        if 1 < y2 - b < 9
        and abs(x - x2) < 4
        and abs(r - r2) < 4
        and abs((b - y) - (bottom - y2)) < 8
        and 57 < y < 82
        and 89 < bottom < 113
    ]
    return pairs[0] if len(pairs) == 1 else None


def detect(ink, head):
    location = window(ink)
    if location is None:
        return None
    left, top, right, bottom = location
    if head:
        x = (left + right) // 2
        # A vertical reaches the top side of 日. A loose dot leaves a gap.
        if ink[top - 14 : top - 5, x - 4 : x + 4].sum(axis=1).min() >= 4:
            return "post"
        above = ink[top - 27 : top - 7, left:right]
        if above.mean(axis=1).max() >= 0.74:
            return "bar"
        return "dot" if above.sum() >= 36 else None
    # Two horizontal strokes cross most of the counter width at two
    # different heights. A rise and diagonal do not have two such runs.
    band = ink[bottom + 10 : bottom + 48, left:right]
    rows = np.flatnonzero(band.mean(axis=1) > 0.9)
    if len(rows) >= 5 and rows[-1] - rows[0] >= 12:
        return "bars"
    if len(rows) < 5 and band.sum() >= 1.5 * (right - left):
        return "rise"
    return None


def observe(image, name):
    if name in STACKED:
        area = name.split("-")[1]
        first = stacked(image >= 97, area)
        return first if first and first == stacked(image >= 161, area) else None
    a = detect(image >= 97, name in HEADS)
    return a if a and a == detect(image >= 161, name in HEADS) else None
