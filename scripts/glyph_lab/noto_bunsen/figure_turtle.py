"""Independent details of 龜 on a 160 ppem proof.

Find the two long stems flanking the centre of the shell. Separate the
crossings of the lower two bars from the shorter neck and from the foot.
Check the relative height of the box on the right against the left comb.
No assumption about the Unicode default or the source contours is needed.
"""

from __future__ import annotations

import cv2
import numpy as np

KINDS = {
    "head": ("頭の左払い", ("long", "brief")),
    "bars": ("中央を通る横画", ("0", "2")),
    "foot": ("右の縦画", ("short", "through")),
    "height": ("右の囲み", ("level", "higher")),
    "neck": ("田の下の横画", ("apart", "span")),
    "gap": ("首と胴", ("gap", "join")),
    "inside": ("右の囲みの中", ("cross", "horizontal")),
}
EXPECTED = {
    f"turtle-{x}-{position}-{choice}": choice
    for x in (55, 83, 108, 118)
    for position, (_, choices) in KINDS.items()
    for choice in choices
}
NAMES = {name: "龜の" + KINDS[name.split("-")[2]][0] for name in EXPECTED}


def stems(ink, x):
    vertical = cv2.morphologyEx(
        ink.astype(np.uint8), cv2.MORPH_OPEN, np.ones((37, 1), np.uint8)
    )
    stats = cv2.connectedComponentsWithStats(vertical)[2]
    bars = [
        (a, a + w, y, y + h)
        for a, y, w, h, n in stats.tolist()[1:]
        if 4 <= w <= 14 and n >= w * h * 0.7
    ]
    choices = []
    for a, l, t, b in bars:
        for r, d, y, f in bars:
            err = abs((l + r) / 2 - x)
            if (
                3 <= r - l <= 22
                and abs(t - y) <= 24
                and err < 12
                and min(b, f) - max(t, y) >= 34
                and abs(b - f) < 24
            ):
                choices.append(
                    (
                        err + 0.16 * abs(y - t) + 0.2 * abs((l - a) - (d - r)),
                        l,
                        r,
                        max(t, y),
                        min(b, f),
                        f - b,
                        a,
                        d,
                    )
                )
    return min(choices)[1:] if choices else None


def bands(col, t, b):
    edges = np.flatnonzero(np.diff(np.r_[False, col, False]))
    return [
        n
        for n, k in edges.reshape(-1, 2).tolist()
        if t - 5 <= n <= b - 3 and k - n >= 2
    ]


def box(ink, d, top, end):
    # Prefer the first continuous stem above and below the crossing.
    right = min(165, d + 49)
    area = ink[top + 4 : end, d:right]
    if area.shape[0] < 9 or area.shape[1] < 10:
        return None
    stems = np.flatnonzero(area.mean(axis=0) >= 0.92)
    last = next((n for n in stems if n >= 9), None)
    if last is None:
        return None
    return ink[top + 6 : end - 1, d + 1 : d + last - 1]


def measure(ink, x, position):
    found = stems(ink, x)
    if not found:
        return None
    l, r, t, b, diff, a, d = found
    h = b - t
    if position == "head":
        # Full-sized 龜 and the reduced form between the two halves of 鬥.
        delta = 44 if t < 60 else 33
        if a < delta or t < 3:
            return None
        tip = ink[t - 3 : t + 11, a - delta : a - delta + 4].sum()
        if tip >= 6:
            return "long"
        if not tip:
            return "brief"
        return None
    if position == "foot":
        if abs(diff) <= 3:
            return "through"
        if diff <= -5:
            return "short"
        return None
    center = bands(ink[:, l:r].mean(1) >= 0.81, t, b)
    if position == "neck":
        return (
            "span" if any(0.095 * h <= n - t <= 0.255 * h for n in center) else "apart"
        )
    if position == "gap":
        return "join" if any(n <= t + 0.13 * h for n in center) else "gap"
    middle = [
        n
        for n in center
        if 0.26 * h <= n - t and n < b - (0.12 * h if diff >= -4 else 2)
    ]
    if position == "bars":
        return str(len(middle)) if len(middle) <= 2 else None
    left = bands(ink[:, a - 4], t, b)
    right = bands(ink[:, d + 3], t, b)
    top = next((y for y in right if y - t > 0.25 * h), None)
    if top is None:
        return None
    desired = t + (0.395 if diff >= -4 else 0.43) * h
    ref = middle or left
    if not ref:
        return None
    first = min(ref, key=lambda u: abs(u - desired))
    if abs(first - desired) > h * 0.14:
        return None
    if position == "height":
        if abs(first - top) <= 1:
            return "level"
        if 2 <= first - top <= 0.18 * h:
            return "higher"
        return None
    end = next(
        (
            z
            for z in reversed(right)
            if 0.62 * h <= z - t < (0.88 * h if diff >= -4 else h)
        ),
        None,
    )
    if end is None:
        return None
    area = box(ink, d, top, end)
    if area is None or min(area.shape) < 7:
        return None
    rows = area.mean(1)
    if (rows > 0.87).sum() >= 2:
        return "horizontal"
    if np.mean(rows >= 0.06) > 0.55:
        return "cross"
    return None


def observe(image, name):
    _, x, position, _ = name.split("-")
    main = measure(image >= 119, int(x), position)
    if main is None:
        return None
    return main if main == measure(image >= 145, int(x), position) else None
