"""Check the components above and below 目 in the 夒 family."""

import itertools

import cv2
import numpy as np

from .figure_grass import intervals

FULL = {"plant", "whole", "herb"}


def counters(mask):
    return cv2.connectedComponentsWithStats(np.uint8(~mask))[2].tolist()[1:]


def eye(mask, region):
    cut = 110 if region in FULL else 124
    if any(
        a >= cut
        and 32 <= b <= 81
        and 5 <= w <= 27
        and 8 <= h <= 25
        and n >= 0.82 * w * h
        for a, b, w, h, n in counters(mask)
    ):
        return "box"
    if mask[59:87, cut:152].sum() > 180:
        return "hook"
    return None


def base(mask, region):
    x = 85 if region in FULL else 106
    result = [
        (a, b, w, h)
        for a, b, w, h, n in counters(mask)
        if abs(a + w / 2 - x) < 13 and 110 <= b < 137 and 17 <= w <= 62 and 7 <= h <= 25
    ]
    if len(result) == 1:
        return result[0]


def legs(mask, region):
    x = 85 if region in FULL else 106
    mid = base(mask, region)
    b = mid[1] if mid else 121
    rows = intervals(mask[84 : b - 8])
    extended = [
        (l, r)
        for row in rows
        for l, r in row
        if l < x + 10 and r >= x + 24 and l >= x - 12 and r - l >= 29
    ]
    if len(extended) >= 2:
        if region == "dress":
            return "fold" if not mask[94:98, 135:146].any() else "loop"
        return "loop"
    if mid and mask[b - 32 : b - 8, x - 30 : x + 32].sum() >= 140:
        return "eight"
    return None


def crossing(mask, region):
    hole = base(mask, region)
    if hole is None:
        return None
    x, b, _w, _h = hole
    if region == "plant" and hook(mask) == "turned":
        return "cross"
    # An extra run appears just before the two left branches meet.
    # A run continuing from above can belong to 八 instead.
    branches = []
    for j in range(b - 11, b + 4):
        row = intervals(mask[j : j + 1])[0]
        for (l, r), (u, v) in itertools.pairwise(row):
            if (
                x - 28 <= l <= x - 4
                and x - 25 <= r <= x - 2
                and x - 13 <= u <= x + 7
                and v >= x - 3
                and not mask[j - 1, l - 1 : r + 1].any()
            ):
                branches.append((j - b, l - x, r - x, u - x))
    return "cross" if branches else "plain"


def hook(mask):
    if base(mask, "plant") is None:
        return None
    return (
        "turned"
        if any(
            26 <= a <= 54
            and 116 <= b <= 137
            and 3 <= w <= 12
            and 3 <= h <= 13
            and n >= 7
            for a, b, w, h, n in counters(mask)
        )
        else "plain"
    )


def roof(mask):
    rows = intervals(mask[30:52])
    y = next(
        (30 + j for j, row in enumerate(rows) if any(r - l >= 105 for l, r in row)),
        None,
    )
    if y is None:
        return None
    row = intervals(mask[y - 1 : y])[0]
    left = any(44 <= l < 80 and r - l >= 4 for l, r in row)
    right = any(83 <= l < 117 and r - l >= 4 for l, r in row)
    if left == right:
        return "joined" if left else "gap"


TITLES = {
    "hook": "目の右の鉤",
    "box": "目の右の囲み",
    "loop": "目の下の儿",
    "eight": "目の下の八",
    "fold": "目の下の折れ",
    "cross": "下の左払いの交差",
    "plain": "下の左払いの交差",
}
EXPECTED = {
    f"pace-{zone}-{v}": v
    for zone in ("whole", "plant", "herb", "right", "dress", "high")
    for v in TITLES
}
NAMES = {k: "夒・夔の" + TITLES[v] for k, v in EXPECTED.items()}
for key, values, title in (
    ("crown", ("joined", "gap"), "虁の草冠と横画"),
    ("tip", ("turned", "plain"), "虁の左下の折れ"),
    ("middle", ("closed", "open"), "夔の目の内側"),
):
    for value in values:
        EXPECTED[f"pace-{key}-{value}"] = value
        NAMES[f"pace-{key}-{value}"] = title


def observe(image, name):
    mask = image >= 128
    _, region, value = name.split("-")
    if region == "crown":
        return roof(mask)
    if region == "tip":
        return hook(mask)
    if region == "middle":
        count = sum(
            63 <= a <= 83
            and 41 <= b <= 85
            and 13 <= w <= 34
            and 4 <= h <= 15
            and n >= 0.92 * w * h
            for a, b, w, h, n in counters(mask)
        )
        if count == 3:
            return "closed"
        if not count and mask[47:89, 68:102].sum() > 200:
            return "open"
        return None
    if value in ("hook", "box"):
        return eye(mask, region)
    if value in ("cross", "plain"):
        return crossing(mask, region)
    return legs(mask, region)
