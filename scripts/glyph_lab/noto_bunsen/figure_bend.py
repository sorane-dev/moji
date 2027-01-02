"""Find the extra stroke immediately above the crossing in 廴.

The two curves in the search kernel are analytical. Only their intersection
is used for alignment. The decision is based on the edges of the actual ink,
with no reference bitmap, data from a font file, or dependence on GID order.
"""

from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np

ANCHORS = (
    (32, 96),
    (32, 128),
    (48, 64),
    (48, 80),
    (48, 128),
    (48, 144),
    (64, 64),
    (64, 128),
    (64, 144),
    (80, 112),
    (80, 128),
    (80, 144),
    (96, 112),
    (96, 128),
)
EXPECTED = {
    f"fork-{x}-{y}-{mode}": mode for x, y in ANCHORS for mode in ("present", "absent")
}
NAMES = {name: "廴の交差の左上に短い払い" for name in EXPECTED}


@lru_cache(maxsize=4)
def crossing(scale):
    y, x = np.mgrid[-17:16, -20:21]
    down = scale * y * (0.58 + 0.015 * y)
    up = -scale * y * (0.58 + 0.012 * y)
    ink = (abs(x - down) < 4 + np.clip(y / 4, -1.7, 1.5)) | (abs(x - up) < 5.2)
    return cv2.GaussianBlur((ink * 255).astype(np.uint8), (5, 5), 1)


def align(image, x, y):
    x0, x1 = max(20, x - 15), min(image.shape[1] - 21, x + 15)
    y0, y1 = max(17, y - 15), min(image.shape[0] - 16, y + 15)
    patch = image[y0 - 17 : y1 + 16, x0 - 20 : x1 + 21]
    dy, dx = np.mgrid[y0 : y1 + 1, x0 : x1 + 1]
    penalty = 0.003 * (abs(dx - x) + abs(dy - y))
    best = []
    for scale in (0.75, 1.1, 1.75, 2.4):
        scores = cv2.matchTemplate(patch, crossing(scale), cv2.TM_CCOEFF_NORMED)
        merit = np.round(scores.astype(float), 5) - penalty
        row, col = np.unravel_index(merit.argmax(), merit.shape)
        best.append((float(merit[row, col]), int(col) + x0, int(row) + y0, scale))
    return max(best)


def trace(ink, x, y, scale):
    """Follow the right edge of the rising arm up from the crossing."""
    centre = x
    edges = []
    for dy in range(1, min(y, 48)):
        runs = np.flatnonzero(np.diff(np.r_[False, ink[y - dy], False])).reshape(-1, 2)
        options = [
            (left, right)
            for left, right in runs
            if left <= centre + 1 and right >= centre - 4
        ]
        if not options:
            if edges or dy >= 6:
                break
            centre -= 0.55 * scale
            continue
        left, right = min(options, key=lambda run: abs(run[1] - 1 - centre))
        if not edges:
            centre -= 0.55 * scale
            if right - left > 14 or right > x + 1 or left >= x - 4:
                continue
        elif right > centre + 3.2 or right < centre - 3 or right - left > 23:
            break
        centre = right - 1
        edges.append((left, right))
    if not 5 <= len(edges) <= 37 or edges[-2][1] >= x:
        return None

    # A branch extends to the left of the main stroke, then turns back.
    # Discard the top scanline as it may be a single antialiased pixel.
    left, right = np.asarray(edges).T
    retreat = left[-2] - min(left[:-2])
    turn = right[-2] - min(right[:-2])
    if turn >= 1 and retreat >= 4:
        return "present"
    if turn <= 1 and retreat <= 2:
        return "absent"
    return None


def observe(image, name):
    _, u, v, _ = name.split("-")
    score, x, y, scale = align(image, int(u), int(v))
    if score < 0.30:
        return None
    ink = image > 113
    votes = [
        trace(ink, x + dx, y + dy, scale)
        for dx, dy in (
            (0, 0),
            (-2, 0),
            (-4, 1),
            (-5, 2),
            (-7, 3),
            (1, -2),
            (-2, -1),
            (0, -2),
        )
    ]
    yes, no = votes.count("present"), votes.count("absent")
    if abs(yes - no) < 2:
        return None
    return "present" if yes > no else "absent"
