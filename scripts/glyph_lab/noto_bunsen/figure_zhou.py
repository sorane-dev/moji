"""Identify the three endings of the central upright in 周.

Locate the white counter of 口 first. Between its roof and the lower
horizontal above, the vertical is absent, extends into the gap, or
reaches the roof. The same distinction applies to narrower components
(e.g. the two figures of 凋) and to 周 under a bamboo crown.
"""

from __future__ import annotations

import cv2
import numpy as np

CENTRES = {
    "left": (48, 98),
    "right": (112, 98),
    "centre": (84, 96),
    "lower": (86, 120),
    "centreup": (84, 73),
    "leftup": (42, 50),
    "lowerleft": (48, 119),
}
EXPECTED = {
    f"zhou-{where}-{ending}": ending
    for where in CENTRES
    for ending in ("stop", "extend", "meet")
}
NAMES = {name: "周の中の縦画" for name in EXPECTED}


def counter(ink, where):
    cx, cy = CENTRES[where]
    data = cv2.connectedComponentsWithStats((~ink).astype(np.uint8))[2]
    candidates = sorted(
        (abs(cx - x - w // 2) + abs(cy - y), x + w // 2, y, w)
        for x, y, w, h, n in data.tolist()
        if abs(cx - x - w // 2) <= 24
        and abs(cy - y) <= 32
        and 7 <= w <= 68
        and 6 <= h <= 42
        and n >= 0.86 * w * h
    )
    if candidates and (len(candidates) == 1 or candidates[0][0] < candidates[1][0]):
        return candidates[0][1:]
    return None


def ending(ink, where):
    box = counter(ink, where)
    if box is None:
        return None
    x, top, width = box
    radius = min(13, max(7, width // 2 + 2))
    area = ink[:top, x - radius : x + radius]
    bars = np.flatnonzero(area.mean(axis=1) >= 0.88)
    if len(bars) < 4:
        return None
    strokes = np.split(bars, np.flatnonzero(np.diff(bars) > 1) + 1)
    if len(strokes) < 3:
        return None
    upper = strokes[-2][-1] + 1
    lower = strokes[-1][0]
    if top - lower > 7 or not 2 <= lower - upper <= 28:
        return None
    cross_section = ink[upper:lower, x - 5 : x + 5].sum(axis=1)
    if cross_section.min() >= 4:
        return "meet"
    if cross_section[:4].max() <= 3:
        return "stop"
    if (cross_section[:5] >= 4).sum() >= 3:
        return "extend"
    return None


def observe(image, name):
    where = name.split("-")[1]
    first = ending(image >= 97, where)
    return first if first and first == ending(image >= 161, where) else None
