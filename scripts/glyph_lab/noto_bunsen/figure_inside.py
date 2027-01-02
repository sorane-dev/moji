"""Local checks for strokes inside larger compounds, at 160 ppem.

Only run these with the region named by a proof row. A lower horizontal
under the strokes of 穴 cannot be taken as the hook on its right leg.
The two types of evidence are measured in independent windows.
"""

from __future__ import annotations

import cv2
import numpy as np

from .figure_grass import intervals

# x,y are the approximate centres of the corresponding openings.
BOXES = {
    "wide": (86, 86),
    "right": (105, 86),
    "left": (62, 86),
    "under": (82, 96),
    "far": (119, 85),
}
# right bend, approximate x midpoint and y midpoint of its horizontal.
LEGS = {
    "hall": (135, 117, 22),
    "cave": (134, 56, 24),
    "under": (120, 110, 26),
    "left": (78, 102, 21),
    "right": (137, 101, 23),
    "low": (121, 121, 27),
}
# First and last concern distinct pairs in the same glyph (𩆄).
KNOTS = {
    "top": (32, 51),
    "side": (66, 75),
    "outer": (78, 77),
    "lower": (35, 87),
    "small": (52, 90),
    "stand": (32, 78),
    "first": (31, 102),
    "last": (36, 124),
}
EXPECTED = {
    **{f"knot-{k}-droplet": "droplet" for k in KNOTS},
    **{f"robe-{k}-{u}": u for k in BOXES for u in ("box", "no-box")},
    **{f"leg-{k}-{u}": u for k in LEGS for u in ("hook", "drop")},
    **{
        f"thread-{x}-{y}-{u}": u
        for x in range(32, 113, 4)
        for y in (120, 128, 136, 144)
        for u in ("stem", "dots")
    },
}
NAMES = {
    name: {
        "knot": "隹の左の短い点",
        "robe": "袞・衮の中央",
        "leg": "右脚の折れ",
        "thread": "糸の中央下",
    }[name.split("-")[0]]
    for name in EXPECTED
}


def mouth(ink, key):
    x, y = BOXES[key]
    stats = cv2.connectedComponentsWithStats((~ink).astype(np.uint8))[2]
    for l, t, w, h, size in stats.tolist()[1:]:
        if abs(l + w / 2 - x) > 15 or abs(t + h / 2 - y) > 13:
            continue
        if w >= 20 and h >= 9 and w <= 84 and h <= 34 and size >= 0.82 * w * h:
            return "box"
    # Do not diagnose an empty bitmap as an open form.
    if ink[y - 16 : y + 16, x - 19 : x + 19].sum() >= 68:
        return "no-box"
    return None


def leg(ink, key):
    x, y, span = LEGS[key]
    lines = intervals(ink[y - 7 : y + 8])
    lengths = []
    for spans in lines:
        width = max(
            [
                r - l
                for l, r in spans
                if abs((l + r) / 2 - x) <= 10 and r - l < 2.35 * span
            ],
            default=0,
        )
        lengths.append(width)
    level = sorted(lengths)[-3]
    if level >= span:
        return "hook"
    if 3 <= level <= span - 2:
        return "drop"
    return None


def thread(ink, x, y):
    # A stem reaches all the way down from the low stroke of 糸. The middle
    # of the three dots may also be nearly vertical, but is detached.
    band = ink[y - 16 : y + 14, x - 10 : x + 11]
    heights = band.sum(axis=0)
    if (heights >= 29).sum() >= 4:
        return "stem"
    if heights.max() <= 25 and band.sum() >= 52:
        return "dots"
    return None


def diagonal(ink, x, y):
    rows = intervals(ink[y - 16 : y + 20, x - 25 : x + 26])
    # Track each candidate's left edge while it runs down and right.
    prev = {}
    length = 0
    for j, row in enumerate(rows):
        current = {}
        for l, r in row:
            if l <= 0 or l >= 48 or r - l < 2:
                continue
            prior = [prev[k] for k in range(l - 3, l + 1) if k in prev]
            if 3 < l < 24:
                prior.append((j, l))
            if not prior:
                continue
            k, u = min(prior)
            current[l] = (k, u)
            if l - u >= 7 and r - l >= 5:
                length = max(length, j - k)
        prev = current
    return length


def knot(ink, key):
    # A short droplet on the left of 雍 bends down to the right. A
    # z-shaped fold instead starts with a stroke sloping the other way.
    x, y = KNOTS[key]
    rise = diagonal(ink, x, y)
    if rise >= 10:
        return "droplet"
    if rise < 6 and diagonal(ink[:, ::-1], ink.shape[1] - 1 - x, y) >= 10:
        return "corner"
    return None


def observe(image, name):
    kind, region, *args = name.split("-")

    def sample(cut):
        ink = image >= cut
        if kind == "knot":
            return knot(ink, region)
        if kind == "robe":
            return mouth(ink, region)
        if kind == "leg":
            return leg(ink, region)
        return thread(ink, int(region), int(args[0]))

    a, b = sample(100), sample(150)
    return a if a == b else None
