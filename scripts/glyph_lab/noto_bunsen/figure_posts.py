"""Classify a single short stroke above a horizontal in an MJ figure.

A position names a neighbourhood on the standard 160 ppem proof.
Locate the bar first and look only above its upper edge, since both a
slanting dot and a vertical may be joined to it. Two verticals of 艹 and
the short sweep of 隹 are outside the scope of this probe.
"""

from __future__ import annotations

import cv2
import numpy as np

EXPECTED = {
    f"cap-{x}-{y}-{mode}": mode
    for x in range(24, 145, 8)
    for y in range(24, 137, 8)
    for mode in ("vertical", "dot")
}
NAMES = {name: "横画の上の一画" for name in EXPECTED}


def bars(ink, x, y):
    top = y - 12
    area = ink[top : y + 16]
    yy, xx = np.diff(np.pad(area, ((0, 0), (1, 1))), axis=1).nonzero()
    groups = []
    for dy, (a, b) in zip(yy[::2].tolist(), xx.reshape(-1, 2).tolist(), strict=True):
        if b - a < 35 or not a + 5 <= x <= b - 5:
            continue
        if not groups or groups[-1][-1][0] != dy - 1:
            groups.append([])
        groups[-1].append((dy, a, b))
    for group in groups:
        if not 2 <= len(group) <= 10 or group[0][0] == 0:
            continue
        row = top + group[0][0]
        yield row, min(a for _, a, b in group), max(b for _, a, b in group)


def shape(mask):
    height, width = mask.shape
    left = mask.argmax(axis=1)
    right = width - mask[:, ::-1].argmax(axis=1)
    # Avoid the serif at the top of the upright and the joins at its base.
    k = min(4, height // 4)
    sway = left[-k:].mean() - left[:k].mean()
    if (
        left.max() - left.min() <= 2
        and (right - left).mean() >= 5
        and right[-k:].mean() >= 6
    ):
        return "vertical"
    if sway >= 3.5 and right[-k:].mean() > right[:k].mean():
        return "dot"
    return None


def mark(ink, x, y):
    choices = []
    for row, l, r in bars(ink, x, y):
        a = max(l + 4, x - 25)
        b = min(r - 4, x + 26)
        area = ink[max(0, row - 40) : row, a:b]
        _, labels, boxes, _ = cv2.connectedComponentsWithStats(area.astype(np.uint8), 8)
        for ident, (u, v, w, h, size) in enumerate(boxes.tolist()[1:], 1):
            offset = abs(a + u + w / 2 - x)
            gap = len(area) - v - h
            if (
                offset > 13
                or gap > 10
                or size < 40
                or not (5 <= w <= 36 and 7 <= h <= 38)
            ):
                continue
            mask = labels[v : v + h, u : u + w] == ident
            kind = shape(mask)
            if kind and not (kind == "vertical" and gap > 1):
                choices.append((abs(row - y) + offset + gap / 2, kind))
    choices.sort()
    if not choices or len(choices) > 1 and choices[1][0] < choices[0][0] + 2:
        return None
    return choices[0][1]


def observe(image, name):
    _, x, y, _ = name.split("-")
    x, y = int(x), int(y)
    low = mark(image >= 100, x, y)
    if low and low == mark(image >= 150, x, y):
        return low
    return None
