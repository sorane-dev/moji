"""Inspect the two upright strokes of 黽 and its lower left shoulder.

Locate the long white channel first. Its two walls can end together
at the bend, or the right one can end short. The sides of the channel
also separate at the *top* of one 𥨫. A separate check measures the
short stroke outside the left wall.
"""

import cv2
import numpy as np

REGIONS = {
    "lower": (83, 119),
    "whole": (82, 86),
    "right": (108, 86),
    "left": (54, 89),
    "leftfoot": (53, 116),
    "rightfoot": (108, 113),
    "high": (82, 57),
}
KINDS = ("closed", "short", "fork", "split", "level", "slope", "gap")
EXPECTED = {f"frog-{r}-{k}": k for r in REGIONS for k in KINDS}
NAMES = {
    name: "黽の中央の縦画" if kind in KINDS[:4] else "黽の左の短い横画"
    for name, kind in EXPECTED.items()
}

for k in ("posts", "diagonals", "dots"):
    EXPECTED[f"frog-head-{k}"] = k
    NAMES[f"frog-head-{k}"] = "敝の内側"


def head(image):
    """Read the two small sides of 敝 separately from the vertical centre."""
    _, parts, stats, _ = cv2.connectedComponentsWithStats(np.uint8(image >= 128))
    sides = [[], []]
    for i, (x, y, w, h, n) in enumerate(stats.tolist()[1:], 1):
        if not (
            18 < x < 79 and 32 < y < 70 and 5 <= w <= 24 and 5 <= h <= 30 and n > 24
        ):
            continue
        rows, cols = np.where(parts == i)
        drift = np.median(cols[rows >= y + 0.65 * h]) - np.median(
            cols[rows < y + 0.35 * h]
        )
        sides[int(x > 49)].append(drift)
    left, right = sides
    if len(left) == len(right) == 2 and min(left + right) > 1:
        return "dots"
    if len(left) == len(right) == 1:
        if left[0] < -2 and right[0] > 2:
            return "diagonals"
        if abs(left[0]) <= 4 and abs(right[0]) <= 3:
            return "posts"
    if not left and len(right) == 1 and right[0] > 2:
        return "attached"


def spans(row):
    return np.flatnonzero(np.diff(np.r_[False, row, False])).reshape(-1, 2).tolist()


def channel(ink, region):
    x, y = REGIONS[region]
    candidates = []
    for a, b in spans(~ink[y]):
        c = (a + b) // 2
        if abs(c - x) > 18 or not 5 <= b - a <= 25:
            continue
        for t, u in spans(~ink[:, c]):
            if not (t < y < u and u - t >= 36 and t >= 12 and u < 164):
                continue
            # Reject a blank column alongside a radical, and the narrow
            # counters of other radicals to its left or right.
            side = ink[t:u, a - 2].sum() + ink[t:u, b + 1].sum()
            if side < (u - t) * 1.32:
                continue
            candidates.append((abs(x - c) + abs(2 * y - t - u) * 0.13, a, b, t, u))
    if candidates:
        return min(candidates)[1:]


def observe(image, name):
    _, region, kind = name.split("-")
    if region == "head":
        return head(image)
    ink = image >= 120
    box = channel(ink, region)
    if box is None:
        return None
    a, b, t, u = box
    if kind not in KINDS[:4]:
        return shoulder(image, box)
    _, cc, stats, _ = cv2.connectedComponentsWithStats((~ink).astype(np.uint8))
    x, y, w, h, size = stats[cc[(t + u) // 2, (a + b) // 2]].tolist()
    if h <= u - t + 5 and w <= b - a + 5 and size > 0.78 * w * h:
        return "closed"
    if (
        t > 25
        and h <= u - t + 5
        and w > 3 * (b - a)
        and ink[t + 2, a - 7 : b + 7].sum() == 0
    ):
        return "fork"
    if y == 0 and ink[u - 3 : u, b : b + 6].sum() >= 10:
        return "split"
    if ink[u - 3 : u, b : b + 6].sum() < 10 and x + w >= b + 12:
        return "short"


def shoulder(image, box):
    a, _b, t, u = box
    _, labels, stats, _ = cv2.connectedComponentsWithStats(np.uint8(image < 215))
    holes = sorted(
        (y, x, w, h)
        for x, y, w, h, n in stats[1:].tolist()
        if 3 <= a - x - w <= 17
        and t + 0.23 * (u - t) < y < t + 0.8 * (u - t)
        and 3 <= h <= 28
        and 6 <= w <= 41
        and n > h * w * 0.67
    )
    if len(holes) == 1 and holes[0][0] > t + 0.5 * (u - t):
        return "gap"
    if len(holes) == 2:
        y, x, w, h = holes[0]
        label = labels[y + h // 2, x + w // 2]
        top = np.argmax(labels[y : y + h, x : x + w] == label, axis=0)
        above = labels[y - 8 : y, x + 1 : x + w - 1] == 0
        heights = above.sum(axis=0)
        third = len(heights) // 3
        if third >= 2 and heights[third:-1].max() - np.median(heights[:third]) >= 2:
            return "slope"
        if np.quantile(top, 0.88) - np.quantile(top, 0.12) >= 1.2:
            return "slope"
        return "level"
