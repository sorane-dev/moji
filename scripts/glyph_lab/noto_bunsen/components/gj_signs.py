"""Small differences in 隹, 月 and 黃 that can survive a whole-template match."""

from __future__ import annotations

import cv2
import numpy as np

from .. import figure_birds, figure_months


def birds(source, proof):
    for _, y, x, _ in figure_birds.counters(source >= 112):
        name = f"bird-{x}-{y}-left"
        a, b = (figure_birds.observe(m, name) for m in (source, proof))
        if a and b and a != b:
            yield name, a, b


def lattice(ink):
    boxes = [
        (x, y, w, h)
        for x, y, w, h, area in cv2.connectedComponentsWithStats(np.uint8(~ink))[
            2
        ].tolist()
        if x > 2 and 8 <= w <= 32 and 6 <= h <= 27 and area >= w * h * 0.85
    ]
    for x, y, w, h in boxes:
        if y <= 37:
            continue
        for a, b, c, d in boxes:
            if abs(b - y) > 2 or abs(d - h) > 3 or not 4 <= a - x - w <= 16:
                continue

            def lower(u, v, m, n):
                return any(
                    abs(l - u) <= 2 and abs(s - m) <= 3 and 2 <= t - v - n <= 8
                    for l, t, s, _ in boxes
                )

            if not lower(x, y, w, h) or not lower(a, b, c, d):
                continue
            middle = (x + w + a) // 2
            for l, t, s, k in boxes:
                if not 11 <= y - t - k <= 40 or abs(2 * l + s - 2 * middle) > 9:
                    continue
                # A continuation from the crossbar under the upper counter
                # to the centre of 田 distinguishes 黄 from 黃.
                base = t + k
                band = ink[base : base + 6, max(0, x - 3) : a + c + 3]
                if band.shape[1] < 24:
                    continue
                join = band.mean(axis=1).max() > 0.87
                gap = int((ink[base:y, middle - 3 : middle + 4].sum(1) == 0).sum())
                if gap >= 3 and not join:
                    yield middle, y, "separate"
                if not gap and join:
                    yield middle, y, "joined"


def yellow(ink):
    found = list(lattice(ink >= 100))
    check = list(lattice(ink >= 167))
    if len(found) == len(check) == 1 and found[0][2] == check[0][2]:
        return found[0]
    return None


def changes(source, proof):
    yield from birds(source, proof)
    for seat in ("left", "wide", "right", "m1", "b1", "b2"):
        name = f"month-{seat}-bars"
        left = figure_months.observe(source, name)
        if left:
            right = figure_months.observe(proof, name)
            if right and left != right and "bars" in (left, right):
                yield name, left, right
    a, b = map(yellow, (source, proof))
    if a and b and a[2] != b[2] and abs(a[0] - b[0]) <= 14 and abs(a[1] - b[1]) <= 14:
        yield f"yellow-{a[0]}-{a[1]}", a[2], b[2]
