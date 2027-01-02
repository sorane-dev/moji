"""Read the 工 inside the left bend of 𤕦, independently of 爻 on the right."""

import itertools

import numpy as np

from .figure_grass import intervals

# x, y, expected midpoint of 工
FOLDS = {
    "left": (40, 90),
    "side": (80, 88),
    "middle": (70, 88),
    "small": (44, 104),
    "under": (51, 137),
}
CROSSES = {"whole": (89, 62, 156, 118, 40), "side": (109, 64, 157, 115, 33)}
EXPECTED = {
    "shared-bag": "pair",
    **{f"fold-{k}": "post" for k in FOLDS},
    **{f"strikes-{k}": "cross" for k in CROSSES},
}
NAMES = {
    n: "折れの内側の工" if n.startswith("fold-") else "爻の横画の有無" for n in EXPECTED
}

NAMES["shared-bag"] = "共と包の左払い"


def sweep(ink):
    gaps = []
    for row in intervals(ink[73:107]):
        for (x, r), (a, b) in itertools.pairwise(row):
            if x < 46 and a < 64 and 5 <= r - x <= 18 and 5 <= b - a <= 22:
                gaps.append(a - r)
    count = sum(7 <= d <= 35 for d in gaps)
    if count >= 6:
        return "pair"
    if gaps and count <= 3:
        return "close"


def post(ink, region):
    x, y = FOLDS[region]
    strokes = intervals(ink)
    # Find a short upright joining two bars. Both intervals alongside
    # the upright must be white over the height of the gap.
    for j in range(y - 10, y + 11):
        for l, r in strokes[j]:
            if not (4 <= r - l <= 14 and abs((l + r) / 2 - x) <= 12):
                continue
            keep = ink[:, l + 1 : r - 1].all(axis=1)
            if not keep[j]:
                continue
            bands = ink[:, l - 5 : r + 5].all(axis=1)
            if bands[j]:
                continue
            up = np.flatnonzero(bands[:j])
            below = np.flatnonzero(bands[j:])
            if not len(up) or not len(below):
                continue
            a, b = up[-1], j + below[0]
            if not 4 <= b - a <= 19 or not keep[a : b + 1].all():
                continue
            if not np.any(
                ink[a + 1 : b, l - 3 : l].any(axis=1)
                & ink[a + 1 : b, r : r + 3].any(axis=1)
            ):
                return "post"


def strikes(ink, region):
    x, y, r, b, w = CROSSES[region]
    spans = intervals(ink[y:b, x:r])
    width = max((t - a for row in spans for a, t in row), default=0)
    if width >= w:
        return "bar"
    if width >= 13 and ink[y:b, x:r].sum() >= 210:
        return "cross"


def observe(image, name):
    if name == "shared-bag":
        return sweep(image >= 130)
    k, v = name.split("-")
    return (post if k == "fold" else strikes)(image >= 130, v)
