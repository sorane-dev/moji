"""The first mark of 訁. A dot, a bar, and both counts under 亠 occur in MJ."""

from __future__ import annotations

import itertools

import cv2
import numpy as np

from .figure_grass import intervals

EXPECTED = {
    "speech-dot": "dot",
    "speech-bar": "horizontal",
    "speech-three": "top3",
    "speech-four": "top4",
    "speech-wide": "horizontal",
    "speech-middle": "horizontal",
    "speech-under": "horizontal",
}
NAMES = {k: "言の上部" for k in EXPECTED}


def high_bar(ink, area):
    l, r, t, b, width, centre = area
    rows = intervals(ink[t:b, l:r])
    runs = [any(a <= centre - l < z and z - a >= width for a, z in row) for row in rows]
    if any(u and v for u, v in itertools.pairwise(runs)):
        return "horizontal"
    return None


def count(ink):
    # Include the horizontal supporting the vertical and stop above 口.
    rows = intervals(ink[29:101, 4:74])
    black = [any(x <= 28 < r and r - x >= 26 for x, r in row) for row in rows]
    m = sum(v and not u for u, v in zip([False] + black, black))
    if m in (3, 4):
        return "top" + str(m)
    return None


def classify(ink, name):
    if name == "speech-middle":
        return high_bar(ink, (43, 103, 13, 38, 24, 75))
    if name == "speech-under":
        return high_bar(ink, (8, 76, 50, 64, 31, 40))
    if name == "speech-wide":
        return high_bar(ink, (14, 143, 12, 38, 55, 64))
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    found = []
    for x, y, w, h, a in stats[1:].tolist():
        if x + w / 2 < 53 and y < 39 and x + w <= 90 and a >= 42:
            found.append((y, x, w, h))
    if not found:
        return None
    y, x, w, h = min(found)
    if w >= 26 and w >= 1.68 * h and h <= 18:
        return "horizontal"
    if w <= 31 and 12 <= h <= 34:
        return "dot"
    if h >= 21 and 41 <= w <= 81:
        # Test a vertical above the first wide horizontal.
        stems = ink[y + 4 : y + 14, x + 12 : x + w - 10].all(axis=0)
        if stems.sum() >= 5:
            return count(ink)
    return None


def observe(image, name):
    value = classify(image >= 95, name)
    return value if value == classify(image >= 170, name) else None
