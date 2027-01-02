"""The head of full-height left-hand 衤, 礻 and 示 at 160 ppem.

Two horizontal strokes, an upright rising from a bar and a sloping
detached dot are different signatures. Scope these tests to individually
inspected entries. A radical in the IDS alone does not choose its form.
"""

import cv2
import numpy as np

from . import figure_posts

EXPECTED = {"left-post": "vertical", "left-dot": "dot", "left-bars": "bars"}
NAMES = {k: "偏の上部" for k in EXPECTED}


SIDES = {"left-coat": "衤", "left-spirit": "礻", "left-altar": "示"}
EXPECTED.update(SIDES)
NAMES.update({k: "偏の形" for k in SIDES})


def classify(mask, *, trim_join=False):
    first = list(figure_posts.bars(mask, 34, 25))
    if first:
        second = list(figure_posts.bars(mask, 34, 56))
        if any(
            16 <= a <= 36 and 21 <= b - a <= 44 and r - l >= 34 and v - u >= 35
            for a, l, r in first
            for b, u, v in second
        ):
            return "bars"
        return None
    bars = [
        row
        for row, l, r in figure_posts.bars(mask, 34, 48)
        if 36 <= row <= 57 and l <= 24 and r >= 45
    ]
    if len(bars) != 1:
        return None
    row = bars[0]
    # A single antialiased pixel of the bar can project into the upright.
    area = mask[6 : row - int(trim_join), 10:57].astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(area, connectivity=8)
    hits = []
    for j, (x, y, w, h, n) in enumerate(stats[1:].tolist(), start=1):
        bottom = len(area) - y - h
        if (
            n < 68
            or h < 13
            or w < 6
            or w > 36
            or y < 1
            or not 12 <= x + w / 2 <= 42
            or bottom > 13
        ):
            continue
        ink = labels[y : y + h, x : x + w] == j
        mode = figure_posts.shape(ink)
        if mode == "vertical" and bottom > 1:
            continue
        hits.append(mode)
    return hits[0] if len(hits) == 1 else None


def observe(image):
    low = classify(image >= 100)
    if low and low == classify(image >= 150):
        return low
    return None
