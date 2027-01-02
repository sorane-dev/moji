"""Check the top frame, descending stroke and lower return in 遷 and 䙴."""

import cv2
import numpy as np

from .figure_grass import intervals

# Top counter centre, and distance to the return in the lower component.
POSITIONS = {
    "wide": (84, 38, 79),
    "side": (104, 38, 79),
    "left": (56, 38, 79),
    "slim": (121, 34, 74),
    "walk": (99, 35, 69),
    "lid": (91, 64, 55),
}


def locate(mask, region):
    x, y, dy = POSITIONS[region]
    stats = cv2.connectedComponentsWithStats(np.uint8(~mask))[2].tolist()[1:]
    holes = [
        (a, b, w, h)
        for a, b, w, h, n in stats
        if w >= 4 and h >= 4 and n >= 0.82 * w * h
    ]
    pairs = []
    for a, b, w, h in holes:
        if abs(a + w / 2 - x) > 17 or abs(b + h / 2 - y) > 13:
            continue
        for l, t, u, v in holes:
            if abs(a - l) > 3 or abs(w - u) > 3 or not 2 <= t - b - h <= 11:
                continue
            pairs.append((abs(a + w / 2 - x) + abs(b + h / 2 - y), l, t, u, v))
    if not pairs:
        return
    _, a, b, w, h = min(pairs)
    x = a + w // 2
    sides = [
        l
        for l, t, u, v in holes
        if abs(t - b) <= 3
        and abs(h - v) <= 3
        and (2 <= l - a - w <= 16 or 2 <= a - l - u <= 16)
        and abs(u - w) <= 7
    ]
    if len(sides) not in (0, 2):
        return
    return (x, b + h, "full" if sides else "part", y + dy)


def shoulder(mask, x, y):
    spans = intervals(mask[y + 7 : y + 42])
    line = next(
        (
            j + y + 7
            for j, row in enumerate(spans)
            if any(l <= x - 17 and r >= x + 17 for l, r in row)
        ),
        None,
    )
    if line is None or line <= y + 5:
        return None
    area = mask[y : line + 2, x - 23 : x + 4]
    cc = cv2.connectedComponents(np.uint8(area))[1]
    start = set(cc[0, 19:]) - {0}
    if not start:
        return None
    return "joined" if start.intersection(cc[-1]) else "gap"


def lower(mask, x, y, region):
    d = {"side": 29, "left": 21, "wide": 40, "slim": 19, "walk": 27, "lid": 31}[region]
    stats = cv2.connectedComponentsWithStats(np.uint8(~mask))[2].tolist()[1:]
    for l, t, w, h, n in stats:
        if (
            abs(t + h / 2 - y) <= 8
            and abs(l + w / 2 - x) <= 11
            and n >= 0.94 * w * h
            and w >= d - 5
            and h >= 5
        ):
            return "box"
    mid = {"wide": 127, "side": 127, "left": 127, "slim": 113, "walk": 113, "lid": 133}[
        region
    ]
    rows = intervals(mask[mid - 6 : mid + 7])
    bottom = [
        (l, r)
        for row in rows
        for l, r in row
        if l <= x - d * 0.63 and r >= x + d * 0.39
    ]
    if region == "lid":
        # There may be 辶 below the turn. Use the interval after the
        # horizontal running under the two descending strokes.
        spans = intervals(mask[105:159])
        levels = [
            j + 105
            for j, row in enumerate(spans)
            if any(l <= x - 11 and r >= x + 6 for l, r in row)
        ]
        runs = [a for a, b in zip(levels, [-2, *levels]) if a > b + 1]
        inner = (
            [j for j in runs if 108 <= j <= 124]
            if x < 95
            else [j for j in runs if 105 <= j <= 118]
        )
        if not inner:
            return None
        top = inner[-1]
        foot = next((j for j in runs if j > top + 5), None)
        if (
            foot
            and 20 <= foot - top < 42
            and mask[top + 6 : foot - 4, x + 4 : x + 36].sum() >= 46
        ):
            return "hook"
        return None
    if bottom:
        return "open"
    if mask[y - 3 : y + 7, x : x + d + 10].sum() >= 32:
        return "hook"


PARTS = {
    "full": "上部の囲み",
    "part": "上部の囲み",
    "joined": "左払いの接続",
    "gap": "左払いの接続",
    "hook": "下の折れ",
    "box": "下の折れ",
    "open": "下の折れ",
}
EXPECTED = {f"shift-{r}-{v}": v for r in POSITIONS for v in PARTS}
NAMES = {n: "䙴の" + PARTS[v] for n, v in EXPECTED.items()}
EXPECTED["shift-eye"] = "tier"
NAMES["shift-eye"] = "目と皿の間の空間"


def tiers(mask):
    stats = cv2.connectedComponentsWithStats(np.uint8(~mask))[2].tolist()[1:]
    holes = [
        (a, b, w, h)
        for a, b, w, h, n in stats
        if w >= 12 and h >= 4 and n >= 0.80 * w * h
    ]
    if sum(44 <= b <= 77 and w >= 57 for a, b, w, h in holes) != 3:
        return None
    if sum(130 <= b <= 150 and 12 <= w <= 28 for a, b, w, h in holes) != 3:
        return None
    if any(
        85 <= b <= 105 and w >= 35 and abs(a + w / 2 - 83) <= 12 for a, b, w, h in holes
    ):
        return "tier"
    return "gap"


def observe(image, name):
    mask = image >= 130
    if name == "shift-eye":
        return tiers(mask)
    _, region, v = name.split("-")
    pos = locate(mask, region)
    if pos is None:
        return None
    x, y, u, b = pos
    if v in ("full", "part"):
        return u
    if v in ("gap", "joined"):
        return shoulder(mask, x, y)
    return lower(mask, x, b, region)
