"""Observe the enclosed crossing and four marks in 鹵 and related figures.

Use the background to locate the actual inside of the frame. A thin contact
can split the background. In some references the tips of one or two marks
touch the crossing or the frame even at large sizes. The reusable presence
test accepts that. The additional spacing test is for the new Regular cuts.
"""

from __future__ import annotations

import cv2
import numpy as np

# Estimated centre and minimum interior dimensions, in 160 ppem coordinates.
PANELS = {
    "dots-upper-right": (110, 52, 40, 23),
    "dots-upper-centre": (83, 57, 64, 18),
    "dots-upper-left": (58, 54, 41, 19),
    "dots-under": (81, 71, 67, 18),
    "dots-lower": (89, 94, 54, 20),
    "dots-left": (38, 97, 23, 55),
    "dots-base": (93, 131, 55, 18),
    "dots-double": (85, 111, 73, 60),
}


def locate(ink, region):
    cx, cy, min_width, min_height = PANELS[region]
    windows = {}
    stats = cv2.connectedComponentsWithStats((~ink).astype(np.uint8), connectivity=4)[2]
    for box in stats[1:]:
        x, y, w, h, area = map(int, box)
        if not x or not y or area < 120 or w < 19 or h < min_height:
            continue
        if abs(y + h / 2 - cy) > 18 or abs(x + w / 2 - cx) > 40:
            continue
        # Disconnected areas spanning the same two rails.
        bounds = (y, y + h)
        l, r = windows.get(bounds, (ink.shape[1], 0))
        windows[bounds] = min(l, x), max(r, x + w)
    found = [
        (x, y, r - x, b - y)
        for (y, b), (x, r) in windows.items()
        if r - x >= min_width and abs(x + r - 2 * cx) <= 33
    ]
    return found[0] if len(found) == 1 else None


def free_marks(ink, frame, n):
    x, y, w, h = frame
    isolated = [[] for _ in range(n)]
    stats = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)[2]
    for row in stats[1:]:
        u, v, r, b, area = map(int, row)
        if area < 4 or not (x < u and y < v and u + r < x + w and v + b < y + h):
            continue
        cx = (u - x + r / 2) / w
        cy = (v - y + b / 2) * n / h
        j = int(cy)
        cy -= j
        if r >= w / 2 and b >= h / (2 * n) and 0.28 < cx < 0.68 and 0.28 < cy < 0.69:
            mark = "cross"
        elif 0.23 < cx < 0.7 and cy < 0.3:
            mark = "top"
        elif 0.24 < cx < 0.75 and cy > 0.68:
            mark = "bottom"
        elif 0.27 < cy < 0.74 and cx < 0.29:
            mark = "left"
        elif 0.25 < cy < 0.74 and cx > 0.69:
            mark = "right"
        else:
            mark = "other"
        isolated[j].append((mark, area))
    return isolated


def between_arms(cell):
    """A short scanline across the two arms also intersects a third stroke."""
    h, w = cell.shape
    for row in cell[round(h * 0.085) : round(h * 0.37)]:
        ends = np.flatnonzero(np.diff(np.r_[False, row, False].astype(np.int8)))
        spans = [(l, r - 1) for l, r in ends.reshape(-1, 2) if r - l >= 2]
        if len(spans) != 3:
            continue
        a, b, c = spans
        if (
            a[0] < w * 0.29
            and b[0] <= w * 0.62
            and b[1] >= w * 0.28
            and c[1] > w * 0.57
        ):
            return True
    return False


def observe(ink, region, *, spacing=False):
    frame = locate(ink, region)
    if frame is None:
        return None
    x, y, w, h = frame
    n = 2 if region == "dots-double" else 1
    cells = np.array_split(ink[y : y + h, x : x + w], n)
    count = 0
    for cell, marks in zip(cells, free_marks(ink, frame, n), strict=True):
        names = {m for m, area in marks if area >= 18}
        if spacing:
            if len(marks) != 5 or names != {"top", "bottom", "left", "right", "cross"}:
                return None
            count += 4
            continue
        # Lack of a clear crossing is inconclusive.
        middle = cell[2 * len(cell) // 5 : 3 * len(cell) // 5, 2 * w // 5 : 3 * w // 5]
        if middle.mean() < 0.10:
            return None
        for label, view in (
            ("top", cell),
            ("bottom", cell[::-1]),
            ("left", cell.T),
            ("right", cell.T[::-1]),
        ):
            count += int(label in names or between_arms(view))
    return count


def measure(bitmap, region, *, spacing=False):
    low = observe(bitmap >= 90, region, spacing=spacing)
    high = observe(bitmap >= 180, region, spacing=spacing)
    return str(low) if low is not None and low == high else None
