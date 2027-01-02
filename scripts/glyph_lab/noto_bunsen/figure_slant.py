"""Measure the head and relative bar lengths of 壬 / 王 from their shared stem.

Positions are approximate anchors on a 160 ppem raster with four pixels
of padding. They describe an area, independent of outline order or GID.
"""

from __future__ import annotations

import numpy as np

ANCHORS = range(26, 127, 20)
EXPECTED = {
    f"staff-{x}-{y}-{mode}": mode
    for x in ANCHORS
    for y in ANCHORS
    for mode in ("left", "flat")
}
NAMES = {name: "王・壬の上の一画" for name in EXPECTED}
LENGTHS = {
    f"reach-{x}-{y}-{mode}": mode
    for x in ANCHORS
    for y in ANCHORS
    for mode in ("middle", "bottom")
}
EXPECTED.update(LENGTHS)
NAMES.update({name: "王・壬で長い横画" for name in LENGTHS})


def stems(image):
    ink = image > 114
    changes = np.diff(np.pad(ink.astype(np.int8), ((1, 1), (0, 0))), axis=0)
    xs, ys = changes.T.nonzero()
    start, stop = ys[::2], ys[1::2]
    groups = []
    for x, y, h in zip(
        xs[::2].tolist(), start.tolist(), (stop - start).tolist(), strict=True
    ):
        if h < 20:
            continue
        for group in reversed(groups):
            if group[-1][0] + 1 == x and abs(group[-1][1] - y) <= 5:
                group.append((x, y, h))
                break
        else:
            groups.append([(x, y, h)])
    for group in groups:
        if not 3 <= len(group) <= 23:
            continue
        x, y, h = np.median(group, axis=0).astype(int).tolist()
        if 19 <= x <= 150:
            yield x, y, h, len(group)


def lower_edge(ink, x, y, direction, width):
    """Trace outwards from the stem. Ignore the thick terminal and junction."""
    samples = []
    length = 0
    for step in range(width // 2 + 16):
        column = x + direction * step
        if not 0 <= column < ink.shape[1] or y < 2 or y + 4 >= ink.shape[0]:
            break
        line = ink[y - 2 : y + 4, column]
        if not line.any():
            break
        if not line[2] and line[3]:
            y += 1
        elif line[1] and not line[0]:
            y -= 1
        elif line[0]:
            y -= 2
        run = ink[y : y + 17, column]
        height = 17 if run.all() else int(np.argmin(run))
        if not height:
            break
        length += 1
        if step >= width // 2 + 3 and height < 12:
            samples.append(y + height)
    if length < 12 or len(samples) < 3:
        return None
    return np.median(samples)


def nearest(image, x, y):
    ink = image > 100
    candidates = []
    for cx, cy, h, w in stems(image):
        if max(abs(cx - x), abs(cy - y)) > 19:
            continue
        left = lower_edge(ink, cx, cy, -1, w)
        right = lower_edge(ink, cx, cy, 1, w)
        if left is not None and right is not None:
            candidates.append((abs(cx - x) + abs(cy - y), left - right, (cx, cy, h, w)))
    if candidates:
        return min(candidates)[1:]
    return None, None


def horizontal(ink, x, top, end, width):
    """Require multiple scanlines. Discard joins to an adjacent component."""
    rows = ink[top:end]
    left = (
        np.argmax(
            np.pad(~rows[:, x::-1], ((0, 0), (0, 1)), constant_values=True), axis=1
        )
        - 1
    )
    right = (
        np.argmax(np.pad(~rows[:, x:], ((0, 0), (0, 1)), constant_values=True), axis=1)
        - 1
    )
    length = left + right + 1
    lines = np.flatnonzero(length >= length.max() - 3)
    if len(lines) < 2 or lines[-1] - lines[0] > 10:
        return None
    row = int(lines.mean())
    short, long = sorted((left[row], right[row]))
    if short < max(width, 10) or long > short * 1.7:
        return None
    if x - left[row] <= 2 or x + right[row] >= ink.shape[1] - 3:
        return None
    return length[row], top + row


def reach(image, stem):
    """Compare the two crossbars. Sloped feet need a different check."""
    x, y, height, width = stem
    ink = image > 108
    split = y + round(height * 0.72)
    mid = horizontal(ink, x, y + round(height * 0.20), split, width)
    base = horizontal(ink, x, split, y + height + 3, width)
    if mid is None or base is None or base[1] - mid[1] < 9:
        return None
    delta = base[0] - mid[0]
    if abs(delta) < 4:
        return None
    return "bottom" if delta > 0 else "middle"


def observe(image, name):
    _, x, y, _ = name.split("-")
    delta, stem = nearest(image, int(x), int(y))
    if stem is None:
        return None
    if name in LENGTHS:
        return reach(image, stem)
    if delta >= 1:
        return "left"
    if delta == 0:
        return "flat"
    return None
