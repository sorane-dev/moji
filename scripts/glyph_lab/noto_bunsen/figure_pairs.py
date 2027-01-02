"""Small strokes in the frames of 麗, above 下, and through the bar in 嘉.

The windows use the common 160 ppem proof. Inspect each inner stroke
separately. A vertical must have white space around the entire stroke.
"""

from __future__ import annotations

import cv2
import numpy as np

from .figure_grass import intervals

FRAMES = (
    (80, 52, 130),
    (90, 52, 134),
    (74, 48, 124),
    (34, 52, 78),
    (50, 52, 118),
    (70, 72, 124),
    (48, 74, 118),
)
REGIONS = {
    f"deer-{x}-{y}": (x, y, "左" if x == a else "右")
    for a, y, b in FRAMES
    for x in (a, b)
}
EXPECTED = {
    **{
        f"{key}-{style}": style
        for key in REGIONS
        for style in ("vertical", "dot", "bars")
    },
    "below-vertical": "vertical",
    **{f"bridge-{style}": style for style in ("ends", "posts", "slanted")},
}
NAMES = {
    name: "嘉の中段"
    if name.startswith("bridge-")
    else "下の上の独立した一画"
    if name.startswith("below-")
    else "麗の" + REGIONS[name.rsplit("-", 1)[0]][2] + "の囲いの中"
    for name in EXPECTED
}


def short_bars(ink, x, y):
    # Each bar must be connected on the left, ending before the right side.
    # Check two runs, with a white interval between. Ignore the roof.
    rows = intervals(ink[y - 9 : y + 15])
    spans = [
        any(
            x - 25 <= a <= x - 12 and x - 4 <= b <= x + 7 and b - a >= 16
            for a, b in row
        )
        for row in rows
    ]
    lines = intervals(np.array([spans]))[0]
    return (
        len(lines) == 2
        and all(3 <= b - a <= 7 for a, b in lines)
        and 7 <= lines[1][0] - lines[0][0] <= 13
    )


def interior(ink, x, y):
    _, cc, boxes, centres = cv2.connectedComponentsWithStats(ink.astype(np.uint8))
    found = []
    for k, ((u, v), (l, t, w, h, size)) in enumerate(
        zip(centres, boxes.tolist(), strict=True)
    ):
        if (
            abs(x - u) > 12
            or abs(y - v) > 10
            or not (5 <= w <= 27 and 9 <= h <= 30 and size >= 34)
        ):
            continue
        part = cc[t : t + h, l : l + w] == k
        left = part.argmax(axis=1)
        if np.ptp(left) <= 2 and w <= h + 2:
            found.append("vertical")
        if np.ptp(left) >= 4 and np.median(left[-3:]) - np.median(left[:3]) >= 3:
            found.append("dot")
    if len(found) == 1:
        return found[0]
    if not found and short_bars(ink, x, y):
        return "bars"
    return None


def bridge(ink):
    # Locate the long horizontal below 吉, then look for strokes continuing
    # below it. A wide dot can touch the bar, but should stop there.
    spans = intervals(ink[90:113])
    rows = [
        i + 90
        for i, row in enumerate(spans)
        if any(b - a > 115 and a < 36 for a, b in row)
    ]
    if not 3 <= len(rows) <= 7 or rows[-1] - rows[0] >= len(rows):
        return None
    a, b = rows[0], rows[-1]

    def stems(band):
        return [
            l
            for row in intervals(band)
            for l, r in row
            if 4 <= r - l <= 23 and 48 <= l <= 112 and r >= 55
        ]

    top = stems(ink[a - 7 : a - 3])
    low = stems(ink[b + 1 : b + 6])
    if len(top) < 6:
        return None
    if not low:
        return "ends"

    def positions(xs):
        return ([t for t in xs if t < 81], [t for t in xs if t > 83])

    before, after = positions(top), positions(low)
    if min(map(len, (*before, *after))) < 3:
        return None
    x, y = (np.median(q) - np.median(p) for p, q in zip(before, after, strict=True))
    if max(abs(x), abs(y)) <= 1.5:
        return "posts"
    if x >= 3 and y <= -3:
        # Both cross the same bar. A dot and a tapered stroke differ in
        # which end is broader. Compare the same left stroke on each side.
        def width(region):
            lengths = [
                r - l
                for row in intervals(region)
                for l, r in row
                if 45 <= l <= 80 and 4 <= r - l <= 23
            ]
            return np.median(lengths) if len(lengths) >= 3 else 0

        upper = width(ink[a - 7 : a - 1])
        lower = width(ink[b + 1 : b + 7])
        if upper and lower:
            if upper - lower >= 2:
                return "slanted"
            if lower - upper >= 1.5:
                return "bulb"
    return None


def observe(image, name):
    region = name.rsplit("-", 1)[0]

    def sample(cut):
        ink = image >= cut
        if region == "bridge":
            return bridge(ink)
        if region == "below":
            return interior(ink, 82, 60)
        x, y, _ = REGIONS[region]
        return interior(ink, x, y)

    a, b = sample(100), sample(150)
    return a if a == b else None
