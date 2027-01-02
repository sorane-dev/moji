"""Distinguish the shared upright of 𠁗 from 奭 or a pair of 目.

Locate the counters in two columns before testing the long strokes.
A premature fork above a lower horizontal creates a triangular counter
between the columns. The two squares of each 百 must survive the edit.
"""

from __future__ import annotations

import cv2
import numpy as np

EXPECTED = {
    "hundreds-open": "open",
    "hundreds-cross": "cross",
    "hundreds-right": "cross",
    "eyes-cross": "eyes",
}
NAMES = {name: "左右の囲みと上下の横画" for name in EXPECTED}
DESCRIPTION = {
    "upper": "上に通し横画がない",
    "early": "下の横画より上で払いが分かれる",
    "open": "左右に百、下に横画なし",
    "cross": "左右に百、下の横画の下で払う",
    "eyes": "左右に目、下の横画の下で払う",
    "cells": "左右の囲みの数が違う",
}


def inspect(mask, partial):
    cells = cv2.connectedComponentsWithStats((~mask).astype(np.uint8), connectivity=8)[
        2
    ].tolist()[1:]
    boxes = [
        (x + w // 2, y, w, h)
        for x, y, w, h, n in cells
        if y >= 43
        and y + h < 125
        and 8 <= w <= 36
        and 5 <= h <= 23
        and n >= w * h * 0.86
    ]

    def stack(lo, hi):
        rows = [r for r in boxes if lo <= r[0] < hi]
        if len(rows) not in (2, 3):
            return None
        xs = sorted(cx for cx, *_ in rows)
        if xs[-1] - xs[0] > 4:
            return None
        return xs[0], len(rows)

    a, b = (
        stack(65, 93) if partial else stack(26, 61),
        stack(120, 146) if partial else stack(94, 138),
    )
    if not (a and b):
        return None
    x, left = a
    end, right = b
    if left != right:
        return "cells"
    rows = mask[:, x:end].all(1)

    def bar(start, stop):
        return any(rows[j - 1] and rows[j] for j in range(start + 1, stop))

    if not bar(24, 50):
        return "upper"
    if not bar(96, 135):
        return "open" if left == 2 else None
    if any(
        x + 7 < u
        and u + w < end - 7
        and 70 <= y
        and y + h <= 135
        and h >= 6
        and n >= 14
        for u, y, w, h, n in cells
    ):
        return "early"
    return "eyes" if left == 3 else "cross"


def observe(image, name):
    partial = name == "hundreds-right"
    low = inspect(image >= 100, partial)
    if low and low == inspect(image >= 150, partial):
        return low
    return None
