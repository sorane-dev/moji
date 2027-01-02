"""Distinguish 儿, 乂 and the two versions of 丷 below the roof of 鬲.

Work in the 160 ppem proof. The approximate centre and width of 冂 select
an occurrence, including the two independent occurrences in MJ054884.
All measurements inside the frame use its observed position and width.
"""

import numpy as np

REGIONS = {
    "right": (112, 85, 79),
    "left": (46, 85, 65),
    "whole": (86, 86, 123),
    "midleft": (73, 87, 61),
    "rightclaw": (105, 116, 40),
    "above-low": (83, 131, 51),
    "under": (102, 113, 103),
    "centre": (84, 85, 52),
    "claw": (88, 115, 51),
    "low": (84, 117, 119),
    "lower-left": (49, 109, 67),
    "lower-right": (116, 110, 76),
    "lower-middle": (84, 116, 55),
    "tiger": (57, 116, 71),
    "above": (59, 76, 64),
    "upper": (42, 61, 60),
    "narrow": (78, 100, 63),
    "second": (118, 85, 64),
}
EXPECTED = {
    f"vessel-{region}-{shape}": shape
    for region in REGIONS
    for shape in ("legs", "cross", "bars", "dots")
}
NAMES = {k: "鬲の中の二画と横画" for k in EXPECTED}


def frame(mask, region):
    x, y, w = REGIONS[region]
    # Detect a long horizontal with a downstroke on both ends.
    block = mask[y - 21 : y + 22]
    full = np.all(block[:, x - int(w * 0.20) : x + int(w * 0.20)], axis=1)
    starts, ends = np.flatnonzero(np.diff(np.r_[False, full, False])).reshape(-1, 2).T
    spans = []
    for p, q in zip(starts, ends, strict=True):
        if q - p < 2 or q - p > 13 or p == 0 or q == len(block):
            continue
        top, bottom = map(int, (y - 21 + p, y - 21 + q))
        row = block[q - 2]
        l = int(np.flatnonzero(~np.r_[False, row[:x]])[-1])
        r = x + int(np.flatnonzero(~np.r_[row[x:], False])[0])
        if not 0.59 * w < r - l < 1.51 * w:
            continue
        sticks = np.all(mask[bottom : bottom + 11], axis=0)
        margin = round(0.20 * (r - l))
        left = np.flatnonzero(sticks[max(0, l - 3) : l + margin])
        right = np.flatnonzero(sticks[r - margin : min(r + 3, len(row))])
        if len(left) < 2 or len(right) < 2:
            continue
        a = max(0, l - 3) + int(left[0])
        b = r - margin + int(right[-1]) + 1
        score = (
            abs(top + bottom - 2 * y) * 0.5
            + abs(a + b - 2 * x) * 0.4
            + abs(b - a - w) * 0.32
        )
        spans.append((score, bottom, a, b))
    if spans and min(spans)[0] < 35:
        return min(spans)[1:]


def horizontals(mask, y, c, width):
    for radius in (int(width * 0.193), round(width * 0.14)):
        rows = np.all(mask[y : y + 55, c - radius : c + radius], axis=1)
        bars = [
            int(a)
            for a, b in np.flatnonzero(np.diff(np.r_[False, rows, False])).reshape(
                -1, 2
            )
            if b - a >= 2 and a >= 6
        ]
        if bars:
            return bars
    return []


def observe(image, name):
    _, region = name.split("-", 1)
    region = region.rsplit("-", 1)[0]
    mask = image >= 113
    span = frame(mask, region)
    if not span:
        return None
    y, left, right = span
    width = right - left
    bars = horizontals(mask, y, (left + right) // 2, width)
    if not bars:
        return None
    height = bars[0]
    inner = mask[y : y + height, left:right]
    # The space between the legs of 儿 starts narrow and opens below.
    # Even if the tips of 丷 touch the roof the gap will usually narrow.
    gaps = []
    for row in inner:
        spaces = np.flatnonzero(np.diff(np.r_[False, ~row, False])).reshape(-1, 2)
        gaps.append(
            max(
                (
                    end - start
                    for start, end in spaces
                    if start < width * 0.6 and end > width * 0.38
                ),
                default=0,
            )
        )
    attached = np.all(inner[: max(1, height // 4)], axis=0)[
        round(width * 0.23) : round(width * 0.78)
    ].sum()
    if (
        attached >= 4
        and gaps[0] <= width * 0.265
        and max(gaps[height // 2 :]) >= gaps[0] + 2
        and min(gaps[: height // 2]) >= gaps[0] - max(2, width * 0.09)
    ):
        return "legs"
    # 乂 crosses the centre of the space. 丷 leaves it empty.
    radius = max(1, round(0.07 * width))
    middle = inner[: height * 3 // 4, width // 2 - radius : width // 2 + radius]
    if (
        attached < 7
        and middle.any(axis=1).sum() >= height * 0.28
        and middle.sum() >= height * 0.85
    ):
        return "cross"
    if len(bars) > 1 and bars[1] - height < 25:
        return "bars"
    return "dots"
