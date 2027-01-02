"""Local check of the short stroke of 隹, including the upright of MJ004178.

Each location in the checklist is an approximate pixel position of the
junction at the top of the middle stem, on the common 160 ppem proof.
Locate the three white counters to its left first. An upper radical can
touch the short stroke, so follow the sides from the bar upwards instead
of counting unconnected components or fitting a whole-glyph template.
"""

from __future__ import annotations

import cv2
import numpy as np

EXPECTED = {
    f"bird-{x}-{y}-{kind}": kind
    for x in range(24, 145, 8)
    for y in range(24, 137, 8)
    for kind in ("left", "vertical")
}
NAMES = {key: "隹の短い画" for key in EXPECTED}


def counters(mask):
    stats = cv2.connectedComponentsWithStats(np.uint8(~mask))[2]
    boxes = [
        (x, y, x + w, y + h)
        for x, y, w, h, n in stats.tolist()
        if 8 <= x <= 138
        and 4 <= w <= 58
        and 3 <= h <= 37
        and 13 < y < 155
        and n >= w * h * 0.83
    ]

    def aligned(u, v):
        l, t, r, b = u
        x, y, a, c = v
        return (
            2 <= y - b <= 8
            and abs(x - l) <= 3
            and abs(r - a) <= 3
            and abs((b - t) - (c - y)) <= 10
        )

    for u in boxes:
        for v in boxes:
            if not aligned(u, v):
                continue
            for w in boxes:
                if not aligned(v, w):
                    continue
                l, t, r, _ = u
                bottom = w[-1]
                if r - l > (bottom - t) * 2.45 or r + 8 > 160:
                    continue
                if mask[t:bottom, r - 1 : r + 14].mean(0).max() < 0.84:
                    continue
                crossings = [
                    mask[y - 6 : y + 1, r - 3 : r + 17].mean(1).max()
                    for y in (u[1], v[1], w[1], bottom + 5)
                ]
                if sum(n >= 0.82 for n in crossings) >= 3:
                    yield l, t, r, bottom


def trace(mask, box):
    _, t, r, b = box
    cross = mask[t - 7 : t, r - 4 : r + 13].mean(1)
    bottom = t - 7 + int(np.argmax(cross >= 0.82)) if cross.max() >= 0.82 else t - 4
    points = []
    limit = max(6, bottom - min(22, max(12, round(0.48 * (b - bottom)))))
    for row in range(bottom - 1, limit - 1, -1):
        spans = (
            np.flatnonzero(np.diff(np.r_[False, mask[row], False]))
            .reshape(-1, 2)
            .tolist()
        )
        centre = r + 4 if not points else sum(points[-1]) * 0.5
        choices = [
            (abs((a + z) * 0.5 - centre), a, z) for a, z in spans if 2 <= z - a <= 23
        ]
        if not choices:
            break
        score, x, z = min(choices)
        if not points:
            if score > 10 and bottom - row < 6:
                continue
            if score > 12:
                break
        elif score >= 7 or abs(points[-1][0] - x) >= 4 or abs(points[-1][1] - z) >= 6:
            break
        points.append((x, z))
    return points


def direction(mask, x, y):
    options = sorted(
        (abs(r - x) + abs(t - y), (l, t, r, b))
        for l, t, r, b in counters(mask)
        if abs(r - x) <= 23 and abs(t - y) <= 23
    )
    if not options:
        return None
    points = trace(mask, options[0][1])
    if len(points) < 4:
        return None
    left, right = zip(*points)
    # A vertical keeps both sides level below the terminal.
    if (
        len(left) >= 8
        and max(left[:8]) - min(left[:8]) <= 1
        and max(right[:8]) - min(right[:8]) <= 1
    ):
        return "vertical"
    # The terminal can turn back towards the left. Check the displacement
    # up to its outermost point and allow a small amount of rounding.
    cut = right.index(max(right))
    move = left[min(cut + 2, len(right) - 1)] - left[0]
    reach = max(right) - right[0]
    rise = max(left[: cut + 3]) - min(left[:2])
    fall = min(left) - max(left[:2])
    if rise >= 1 and move >= 1 and reach >= 2 and fall >= -1:
        return "left"
    if left[-1] - left[0] >= 2 and reach >= 1 and fall >= -1:
        return "left"
    if fall <= -1 and left[-1] < left[0]:
        return "dot"
    return None


def observe(image, name):
    _, x, y, _ = name.split("-")
    values = []
    for level in (90, 166, 117, 78, 181):
        result = direction(image >= level, int(x), int(y))
        values.append(result)
        if result and values.count(result) >= 3:
            return result
    return None
