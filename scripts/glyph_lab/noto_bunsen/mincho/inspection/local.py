"""Local comparisons on normalized ink boxes, for ranking and localization only.

The three inputs have the same registered figure number. A is the original
IPAmj or GJ figure, K is Bunsen KAGE, B is the already-built OFL result.
Never send any of these measurements back to the outline builder.
"""

from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np

# A metric and an indicative rectangle are stored for each detector. These
# lengths are calibrated to the 112 pixel ink box, not the size of the font.
RULES = (
    ("joined_bar", "横画の切れ目がない", 75),
    ("split_bar", "横画が分かれる", 66),
    ("new_dot", "離れた点が多い", 3),
    ("lost_dot", "離れた点が少ない", 3),
    ("lost_cells", "小さな囲みが減る", 2),
    ("new_cells", "小さな囲みが増える", 3),
    ("lost_horizontal", "局所の横画が少ない", 80),
    ("new_vertical", "局所の縦画が多い", 34),
)
WIDTH = 5
LENGTH = WIDTH * len(RULES)
EMPTY = (0, 0, 0, 0, 0)


@lru_cache(maxsize=64)
def kernel(w, h):
    return np.ones((h, w), np.uint8)


def expand(a, x, y):
    return cv2.dilate(a, kernel(2 * x + 1, 2 * y + 1))


def stroke(a, n):
    return cv2.morphologyEx(
        a, cv2.MORPH_OPEN, kernel(n, 1), borderType=cv2.BORDER_CONSTANT, borderValue=0
    )


def close(a, n):
    return cv2.morphologyEx(
        a, cv2.MORPH_CLOSE, kernel(n, 1), borderType=cv2.BORDER_CONSTANT, borderValue=0
    )


def peak(mask, n, transpose=False):
    """Maximal local count. A stable, top-left tie break fixes the frame."""
    if not cv2.countNonZero(mask):
        return EMPTY
    sums = cv2.boxFilter(
        mask, cv2.CV_32F, (n, n), normalize=False, borderType=cv2.BORDER_CONSTANT
    )
    _, value, _, (x, y) = cv2.minMaxLoc(sums)
    x0, y0 = max(0, x - n // 2), max(0, y - n // 2)
    left, top, w, h = cv2.boundingRect(mask[y0 : y + n // 2 + 1, x0 : x + n // 2 + 1])
    x, y = x0 + left, y0 + top
    return (value, y, x, h, w) if transpose else (value, x, y, w, h)


def breaks(a):
    # Check for an uninterrupted bar on one side against a clear gap
    # flanked by two collinear strokes on the other. Reject a pinhole,
    # a minor break at an intersection, or a gap beyond the end of a bar.
    line = expand(stroke(a, 13), 0, 2)
    space = 1 - expand(a, 0, 5)
    gap = stroke(close(line, 37) & (1 - line) & space, 5)
    long = cv2.erode(a, kernel(27, 1), borderType=cv2.BORDER_CONSTANT, borderValue=0)
    return gap, long


def bridges(inks):
    (ga, sa), (gk, sk), (gb, sb) = map(breaks, inks)
    joined = expand(sb, 1, 4) & ga & expand(gk, 3, 3)
    split = sa & expand(sk, 3, 4) & expand(gb, 3, 4)
    return peak(joined, 19), peak(split, 19)


def isolated(ink):
    _, labels, stats, centres = cv2.connectedComponentsWithStats(ink, connectivity=8)
    for i, (row, pt) in enumerate(zip(stats[1:], centres[1:], strict=True), 1):
        x, y, w, h, area = map(int, row)
        if 4 <= w <= 25 and 5 <= h <= 26 and area >= 28 and area >= 0.23 * w * h:
            # An enclosed rectangle can be dot-sized, but its centroid is
            # white. A dot candidate must carry ink at its own centre.
            u, v = int(pt[0] + 0.5), int(pt[1] + 0.5)
            if labels[v, u] == i:
                yield u, v, area, x, y, w, h


def nearby(x, y, others, squared):
    return any((x - i) ** 2 + (y - j) ** 2 <= squared for i, j, *_ in others)


def dots(a, k, b):
    extra, missing = EMPTY, EMPTY
    for x, y, area, *box in isolated(b.ink):
        dist = float(min(a.distance[y, x], k.distance[y, x]))
        weight = dist * min(1, area / 90)
        if weight > extra[0]:
            extra = (round(weight, 3), *box)
    other = list(isolated(k.ink))
    for x, y, area, *box in isolated(a.ink):
        error = min(
            (((x - i) ** 2 + (y - j) ** 2) ** 0.5 for i, j, *_ in other), default=11
        )
        weight = float(b.distance[y, x]) * max(0, 1 - error / 11) * min(1, area / 90)
        if weight > missing[0]:
            missing = (round(weight, 3), *box)
    return extra, missing


def cells(a, k, b):
    # Match by position instead of intersecting outlines. Large open
    # counters can touch an adjacent stroke differently between families.
    def centers(source):
        return [
            (int(x + 0.5), int(y + 0.5), area)
            for x, y, area in source.space
            if area >= 32
        ]

    def region(points):
        if not points:
            return EMPTY
        # Mark the densest group, not an area spanning two faraway radicals.
        cx, cy = max(
            points,
            key=lambda p: sum(
                (p[0] - x) ** 2 + (p[1] - y) ** 2 <= 32**2 for x, y in points
            ),
        )
        xs, ys = zip(
            *[(x, y) for x, y in points if (cx - x) ** 2 + (cy - y) ** 2 <= 32**2],
            strict=True,
        )
        return (
            len(points),
            min(xs) - 5,
            min(ys) - 5,
            max(xs) - min(xs) + 11,
            max(ys) - min(ys) + 11,
        )

    left, middle, right = map(centers, (a, k, b))
    missing = [
        (x, y)
        for x, y, m in left
        if m >= 85 and nearby(x, y, middle, 64) and not nearby(x, y, right, 99)
    ]
    added = [
        (x, y)
        for x, y, m in right
        if m >= 85 and not nearby(x, y, left, 99) and not nearby(x, y, middle, 99)
    ]
    return region(missing), region(added)


def away(lines, *, inclusive):
    if not cv2.countNonZero(lines):
        return np.ones_like(lines)
    d = cv2.distanceTransform(1 - lines, cv2.DIST_L2, 5)
    return (d >= 6 if inclusive else d > 6).astype(np.uint8)


def horizontal(inks):
    a, k, b = (stroke(ink, 19) for ink in inks)
    return peak(a & expand(k, 4, 6) & away(b, inclusive=False), 15)


def vertical(a, k, b):
    def gap(p):
        return expand(
            close(stroke(p.ink.T, 7), 29) & (p.distance.T > 2.5).astype(np.uint8), 1, 6
        )

    mask = stroke(b.ink.T, 19) & gap(a) & gap(k)
    if not cv2.countNonZero(mask):
        return EMPTY
    for p in (a, k):
        mask &= away(stroke(p.ink.T, 19), inclusive=True)
    return peak(mask, 13, transpose=True)


def measure(a, k, b):
    if np.array_equal(a.ink, b.ink):
        return [0] * LENGTH
    inks = a.ink, k.ink, b.ink
    results = (
        *bridges(inks),
        *dots(a, k, b),
        *cells(a, k, b),
        horizontal(inks),
        vertical(a, k, b),
    )
    return [value for result in results for value in result]
