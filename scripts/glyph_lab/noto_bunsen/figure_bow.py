"""Locate the pair of counters of 虫, then inspect the 厶 or 口 above them."""

import cv2
import numpy as np

REGIONS = {
    "top": (109, 59),
    "whole": (108, 96),
    "right": (125, 96),
    "bottom": (109, 110),
}
EXPECTED = {
    f"bow-{region}-{k}": k for region in REGIONS for k in ("box", "joined", "apart")
}
NAMES = {name: "強・强の虫の上" for name in EXPECTED}


def stem(mask, region):
    cx, cy = REGIONS[region]
    holes = [
        (x, y, w, h)
        for x, y, w, h, n in cv2.connectedComponentsWithStats(np.uint8(~mask))[2][
            1:
        ].tolist()
        if w >= 6
        and h >= 5
        and n > 0.78 * w * h
        and abs(x + w / 2 - cx) < 42
        and y + h / 2 <= cy + 20
    ]
    candidates = []
    for x, y, w, h in holes:
        for a, b, u, v in holes:
            if not (
                4 <= a - (x + w) <= 19
                and abs(y - b) <= 3
                and abs(h - v) <= 6
                and abs(u - w) <= 10
            ):
                continue
            middle = (x + w + a) // 2
            cost = abs(middle - cx) + abs(y + h / 2 - cy)
            if cost <= 22:
                candidates.append((cost, middle, y, a - x - w))
    if candidates:
        return (*min(candidates)[1:], holes)


def observe(image, name):
    region = name.split("-")[1]
    mask = image >= 130
    found = stem(mask, region)
    if not found:
        return None
    c, y, d, holes = found
    if any(
        x < c - w * 0.23
        and x + w > c + w * 0.23
        and y - 49 < t + h <= y - 11
        and w > 14
        for x, t, w, h in holes
    ):
        return "box"
    # Follow the upright to the next transverse stroke. An uninterrupted
    # channel reaches the slant, with a gap above it. A detached stem
    # has a second gap under the slant.
    r = max(2, d // 3)
    band = mask[: y - 4, c - r : c + r + 1].any(axis=1)[::-1]
    spans = np.flatnonzero(np.diff(np.r_[False, band, False])).reshape(-1, 2).tolist()
    if not spans or spans[0][0] > 1:
        return None
    lengths = [(l, r) for l, r in spans if r - l >= 2 and l < 39]
    if not lengths:
        return None
    if len(lengths) > 1 and lengths[1][0] - lengths[0][1] <= 6:
        return "apart"
    if 11 <= lengths[0][1] <= 38:
        return "joined"
