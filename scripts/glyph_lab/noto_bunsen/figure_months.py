"""Distinguish the two marks within 月, even when a dot touches a side."""

import itertools

import numpy as np

from .figure_grass import intervals

# Horizontal centre, vertical centre of the two strokes, approximate pitch.
SEATS = {
    # Position of 前 in free, nested and stacked settings.
    "fbow": (85, 70, 16),
    "fcap": (52, 92, 11),
    "fcut": (53, 74, 16),
    "fhigh": (59, 62, 13),
    "fhighcut": (53, 71, 14),
    "fhot": (53, 81, 18),
    "flayer": (84, 121, 17),
    "fleft": (33, 104, 25),
    "flow": (56, 130, 15),
    "fmain": (54, 104, 25),
    "fmid": (87, 93, 14),
    "fside": (86, 104, 25),
    "fsmall": (83, 79, 15),
    "ftop": (85, 66, 14),
    "fwide": (56, 116, 20),
    "left": (40, 81, 35),
    "wide": (56, 82, 35),
    "walk1": (83, 83, 23),
    "walk2": (131, 83, 23),
    "sider": (90, 82, 35),
    "cave1": (50, 110, 22),
    "cave2": (118, 110, 22),
    "plate1": (51, 58, 21),
    "plate2": (118, 58, 21),
    "peakt1": (51, 45, 16),
    "peakt2": (118, 45, 16),
    "r1": (80, 82, 35),
    "r2": (132, 82, 35),
    "l1": (33, 82, 35),
    "l2": (75, 82, 35),
    "s1": (80, 104, 24),
    "s2": (131, 104, 24),
    "m1": (40, 103, 24),
    "m2": (87, 103, 24),
    "right": (128, 82, 35),
    "b1": (51, 100, 25),
    "b2": (117, 100, 25),
    "hall": (128, 98, 29),
    "x1": (50, 82, 36),
    "x2": (119, 82, 36),
    "t1": (51, 50, 17),
    "t2": (118, 50, 17),
    "z1": (50, 118, 17),
    "z2": (116, 118, 17),
    "d1": (67, 100, 26),
    "d2": (128, 100, 26),
    "h1": (50, 119, 19),
    "h2": (116, 119, 19),
    "bag1": (76, 92, 21),
    "bag2": (111, 92, 21),
    "mini1": (101, 82, 35),
    "mini2": (139, 82, 35),
    "bon1": (52, 103, 16),
    "bon2": (114, 103, 16),
    "ear1": (34, 67, 15),
    "ear2": (79, 67, 15),
    "c": (82, 50, 17),
    "c2": (109, 52, 17),
    "zs1": (85, 116, 17),
    "zs2": (133, 116, 17),
    "ct1": (51, 63, 14),
    "ct2": (118, 63, 14),
}


def frame(mask, zone):
    cx, cy, pitch = SEATS[zone]
    # Two nearly continuous uprights constrain the search to the inner marks.
    d = round(0.87 * pitch)
    band = mask[cy - d : cy + d + 1]
    runs = intervals((band.sum(axis=0) >= 0.83 * len(band))[None, :])[0]
    xs = [(l, r) for l, r in runs if 4 <= r - l < 18]
    pairs = [
        (abs((l + r) * 0.5 - cx), l, r)
        for (_, l), (r, _) in itertools.pairwise(xs)
        if 6 <= r - l <= 62 and abs(l + r - 2 * cx) <= 28
    ]
    if not pairs:
        return None
    _, l, r = min(pairs)
    return l, r


def signals(mask, zone):
    _cx, cy, pitch = SEATS[zone]
    bounds = frame(mask, zone)
    if not bounds:
        return None
    l, r = bounds
    # Align the stroke pair to the upper edge of this particular 月.
    y0 = round(cy - 1.46 * pitch)
    full = mask[:, l + 1 : r - 1].mean(axis=1)
    bars = [
        (a + b - 1) / 2
        for a, b in intervals((full >= 0.87)[None, :])[0]
        if 2 <= b - a <= 9 and abs((a + b - 1) / 2 - y0) < min(17, 0.75 * pitch)
    ]
    if bars:
        best = min(bars, key=lambda b: abs(b - y0))
        cy = round(best + 1.48 * pitch)
    d = round(1.2 * pitch)
    crop = mask[cy - d : cy + d + 1, l + 1 : r - 1]
    points = []
    for x, row in enumerate(intervals(crop.T)):
        for a, b in row:
            if a > 0 and b < len(crop) and b - a >= 2 and b - a <= min(17, pitch * 0.8):
                points.append((x, (a + b - 1) * 0.5 - d))
    if not points:
        return None
    vx, vy = np.array(points).T
    # In small components the bottom dot can reach the halfway point.
    limit = -0.13 * pitch if pitch <= 15 else 0.0
    keep = []
    for sign in (-1, 1):
        use = ((vy - limit) * sign > 0) & (vy * sign <= pitch * 0.94)
        if use.sum() < 3:
            return None
        dx, dy = vx[use], vy[use]
        spread = dx - dx.mean()
        if spread @ spread < 1:
            return None
        slope = spread @ (dy - dy.mean()) / (spread @ spread)
        keep.append((float(slope), float(np.std(dy)), len(dy), r - l))
    return keep


EXPECTED = {
    f"month-{seat}-{v}": ("two-dots" if v == "dots" else v)
    for seat in SEATS
    for v in ("bars", "dots", "mixed")
}


def label(key):
    seat = key.split("-")[1]
    if seat.startswith("f"):
        return "前の月の内側"
    if seat in ("left", "wide"):
        return "月偏の内側"
    _, y, _ = SEATS[seat]
    part = (
        "左の月"
        if seat.endswith("1")
        else "右の月"
        if seat.endswith("2") and seat != "c2"
        else "月"
    )
    if y <= 64:
        part = "上段の" + part
    elif y >= 115:
        part = "下段の" + part
    return part + "の内側"


NAMES = {name: label(name) for name in EXPECTED}

for side in ("left", "wide"):
    for v in ("closed", "open"):
        key = f"month-{side}-{v}"
        EXPECTED[key] = v
        NAMES[key] = "月の二横と右の縦画"
for v in ("joined", "separate"):
    key = "dragon-head-" + v
    EXPECTED[key] = v
    NAMES[key] = "龍の二本目の横画と左右の縦画"


def contact(mask, zone):
    edges = frame(mask, zone)
    if edges is None:
        return None
    left, right = edges
    spans = mask[46:119, left - 1 : right + 1].all(axis=1)
    hits = intervals(spans[None, :])[0]
    if len(hits) == 2:
        return "closed"
    if not hits and signals(mask, zone):
        return "open"
    return None


def dragon(mask):
    # Only use on 𦢫 and 朧 with two horizontals above 丷.
    if not mask[16:29, 66:95].all(axis=1).any():
        return None
    lengths = [
        r - l for row in intervals(mask[32:47]) for l, r in row if l < 72 and r > 90
    ]
    if not lengths:
        return None
    if max(lengths) >= 64:
        return "joined"
    if 37 <= max(lengths) <= 55:
        return "separate"
    return None


def observe(image, name):
    if name.startswith("dragon-"):
        return dragon(image >= 128)
    if name.endswith(("-open", "-closed")):
        return contact(image >= 128, name.split("-")[1])
    data = signals(image >= 128, name.split("-")[1])
    if not data or any(n < 0.24 * w for _, _, n, w in data):
        return None
    if all(
        abs(rise) < 0.10 and spread < 1.2 and n >= 0.50 * w
        for rise, spread, n, w in data
    ):
        return "bars"
    if all(0.16 < rise < 1.8 and spread > 1 for rise, spread, _, _ in data):
        return "two-dots"
    if data[0][0] > 0.16 and data[1][0] < -0.12:
        return "mixed"
    return None
