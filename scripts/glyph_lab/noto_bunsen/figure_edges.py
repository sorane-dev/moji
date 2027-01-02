"""Local checks on the 160 ppem proof of 邊, 邉 and their compounds.

The two top forms have different numbers of inside bars. The lowest
compartment can instead be the space above 冖. Resolve the connection
before counting the actual interior bars. Test the leg below 冖 separately.
"""

from __future__ import annotations

import cv2
import numpy as np

from .figure_grass import intervals

LEVELS = {
    "bars": {"1": "一本", "2": "二本"},
    "join": {
        "free": "離れる",
        "middle": "中央",
        "sides": "左右",
        "three": "左右と中央",
    },
    "leg": {
        "hook": "曲げてはねる",
        "level": "横で止める",
        "dot": "点",
        "fall": "右払い",
        "bar": "短い横画から右払い",
    },
}
LABELS = {"bars": "白・自の内側の横画", "join": "冖への接続", "leg": "冖の下の右脚"}
EXPECTED = {
    f"edge-{feature}-{key}": key for feature, values in LEVELS.items() for key in values
}
NAMES = {name: LABELS[name.split("-")[1]] for name in EXPECTED}


def upper(ink):
    stats = cv2.connectedComponentsWithStats((~ink).astype(np.uint8), connectivity=4)[2]
    cells = [
        (x, y, w, h)
        for x, y, w, h, n in stats.tolist()[1:]
        if 18 <= y <= 84
        and 3 <= h <= 22
        and 24 <= w <= 72
        and 86 <= x + w / 2 <= 135
        and n >= 0.84 * w * h
    ]
    if len(cells) < 2:
        return None
    # In 𠥫 two unrelated compartments sit above 自.
    stacks = [
        [
            cell
            for cell in cells
            if abs(cell[0] - a) <= 3 and abs(cell[0] + cell[2] - a - span) <= 3
        ]
        for a, _, span, _ in cells
    ]
    cells = max(stacks, key=len)
    if not 2 <= len(cells) <= 4:
        return None
    left, y, w, h = cells[-1]
    right = left + w
    edge = y + h
    # Seek the first continuous band after the bottom side of 白 or 自.
    # If its uprights already run down to 冖, that side *is* the band.
    band = ink[edge : edge + 24, left - 8 : right + 8].mean(axis=1)
    turns = np.flatnonzero(band < 0.88)
    if not turns.size:
        return None
    stop = int(turns[0])
    roof = edge
    if stop < 9:
        starts = np.flatnonzero(band[stop + 1 :] > 0.91)
        if starts.size:
            roof = edge + stop + 1 + int(starts[0])
    if band[roof - edge] < 0.9:
        return None
    above = ink[roof - 3 : roof]
    side1 = above[:, left - 9 : left].sum(axis=1).min()
    side2 = above[:, right : right + 9].sum(axis=1).min()
    if (side1 >= 4) != (side2 >= 4):
        return None
    x = (left + right) // 2
    middle = above[:, x - 9 : x + 9].sum(axis=1).min() >= 4
    if middle:
        # A leaning dot can touch both horizontals in a tight setting.
        # Its left edge moves to the right as it approaches the roof.
        stem = ink[roof - 9 : roof, x - 12 : x + 12]
        pos = stem.argmax(axis=1)
        pos = pos[(pos > 0) & (pos <= 14)]
        if len(pos) < 4 or pos[-2:].mean() - pos[:2].mean() > 2:
            return None
    if side1 >= 4:
        mode = "three" if middle else "sides"
    else:
        mode = "middle" if middle else "free"
    bars = len(cells) - 1 - int(mode == "sides")
    if bars not in (1, 2):
        return None
    return str(bars), mode, roof, x, w


def terminal(area, width):
    # The right stroke of 儿 starts at the roof. Follow it down until it
    # turns, then measure the rise at its other end, clear of the roof.
    spans = [
        (j, a, b)
        for j, row in enumerate(intervals(area[5:24]), 5)
        for a, b in row
        if 16 <= a <= 33 and b - a >= 0.68 * width
    ]
    if not spans:
        return None
    top = spans[0][0]
    right = max(b for y, _, b in spans if y <= top + 4)
    height = np.cumprod(area[:top, right - 10 : right][::-1], axis=0).sum(axis=0).max()
    return "hook" if height >= 3 else "level"


def leg(ink, roof, x, width):
    stops = np.flatnonzero(ink[roof : roof + 12, x - 15 : x + 15].mean(axis=1) < 0.7)
    if not len(stops):
        return None
    y = roof + int(stops[0])
    area = ink[y : y + 38, x - 18 :]
    if area[:8, 20:38].all(axis=0).sum() >= 4:
        return terminal(area, width)
    if area[:13, 12:28].all(axis=1).sum() >= 2:
        return "bar"
    # A sweep ends in a triangular tip. The end of a dot is round. In 谷
    # the sweep may also meet the mouth, giving one much wider component.
    _, labels, boxes, _ = cv2.connectedComponentsWithStats(
        area.astype(np.uint8), connectivity=8
    )
    joined = False
    for k, (i, j, w, h, size) in enumerate(boxes.tolist()[1:], 1):
        if size < 85 or j > 9 or w < 17 or h < 10:
            continue
        if i < 10 and w >= 58 and h >= 24:
            joined = True
        if not 18 <= i <= 39:
            continue
        part = labels[j : j + h, i : i + w] == k
        setback = w - 1 - int(np.flatnonzero(part[-2:].any(axis=0))[-1])
        return "fall" if setback >= 4 and part.sum(axis=1).max() >= 21 else "dot"
    return "fall" if joined else None


def observe(image, name):
    kind = name.split("-")[1]

    def sample(cut):
        ink = image >= cut
        result = upper(ink)
        if not result:
            return None
        bars, mode, y, x, w = result
        if kind == "bars":
            return bars
        if kind == "join":
            return mode
        return leg(ink, y, x, w)

    first = sample(100)
    return first if first and first == sample(150) else None
