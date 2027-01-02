"""Small right-hand components of 衤 and 示, with independent controls.

Each probe is scoped to a family by figure-checks.tsv. It only receives
the impression, not the identity of a glyph or its expected description.
"""

from __future__ import annotations

import itertools

import cv2
import numpy as np

from . import figure_posts

EXPECTED = {
    "hole-bar": "vertical-bar",
    "tiers-detached": "separated",
    "tiers-three": "three-cells",
    "tiers-post": "post-joined",
    "stem-closed": "closed",
    "stem-open": "open",
    "bars-continuous": "continuous",
    "bars-broken": "broken",
    "slants-two": "double",
    "slants-joined": "joined",
    "woods-four": "four",
    "cloth-roof": "pairs",
    "field-joined": "connected",
    "top-sweep": "sweep",
    "top-claws": "claws",
}
NAMES = {
    "hole-bar": "穴の頭と八",
    "tiers-detached": "畐の段数",
    "tiers-three": "畐の段数",
    "tiers-post": "畐の段数",
    "stem-closed": "申の縦画",
    "stem-open": "旁の縦画",
    "bars-continuous": "異の中央",
    "bars-broken": "異の中央",
    "slants-two": "囲みの交差",
    "slants-joined": "囲みの交差",
    "woods-four": "四つの来",
    "cloth-roof": "厂の内側",
    "field-joined": "田の上の土",
    "top-sweep": "奚の上部",
    "top-claws": "奚の上部",
}
DESCRIPTION = {
    "vertical-bar": "頭は縦画、八の右払いの上に短い横画",
    "vertical-plain": "頭は縦画、八に横画がない",
    "dot-bar": "頭は点、八の右払いの上に短い横画",
    "dot-plain": "頭は点、八に横画がない",
    "separated": "田と口の間が離れている",
    "three-cells": "田の上に空きが三段、上端は横画",
    "post-joined": "田の上に空きが三段、上端から縦画が突き出る",
    "closed": "横画が中央の縦画につながり、四つの空間を囲む",
    "open": "左右の画と中央の縦画の間に隙間がある",
    "continuous": "田と共の縦画をつなぎ、横画を通す",
    "broken": "田と共の縦画をつなぎ、横画を中央で切る",
    "gap": "田と共の縦画の間に隙間がある",
    "two-cells": "田の上の空きが二段",
    "double": "囲みの中で左払い二本が右下への一画と交差",
    "joined": "内側にもう一つ閉じた空間があるか、枠に接続",
    "single": "囲みの中で左払い一本が交差",
    "four": "四つの木の横画の間に一対ずつ点と払い",
    "trees": "木の左右に独立した点と払いがない",
    "pairs": "厂の中に廿が二つ",
    "loose": "厂の上部が離れているか、廿の下が閉じていない",
    "connected": "中央の縦画が下の横画につながる",
    "separate": "中央の縦画と下の横画に隙間がある",
    "sweep": "上の横長の払いから左へ続けて払う",
    "claws": "上の横長の払いを独立させ、下に点と払いを置く",
}


def stats(mask):
    for x, y, w, h, count in cv2.connectedComponentsWithStats(
        mask.astype(np.uint8), connectivity=8
    )[2].tolist()[1:]:
        if count >= 10 and x and y:
            yield x, y, w, h


def crossings(mask):
    """Count the deep notches between terminals (six or four).

    The two strokes descending to the left intersect the one descending to
    the right. Joining the diagonals to each other or the frame changes
    the nesting of white cells, even at the same stroke count.
    """
    paths, tree = cv2.findContours(
        mask.astype(np.uint8), cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE
    )
    if tree is None:
        return None
    cells = []
    for i, c in enumerate(paths):
        _, _, child, parent = tree[0, i]
        if parent < 0:
            continue
        x, y, w, h = cv2.boundingRect(c)
        if not (38 <= y <= 117 and w >= 15 and 8 <= h <= 71):
            continue
        cells.append((x, y, w, h))
        if w < 33 or h < 24 or child < 0:
            continue
        if tree[0, child, 2] >= 0:
            return "joined"
        mark = paths[child]
        if len(mark) < 4:
            continue
        try:
            dips = cv2.convexityDefects(mark, cv2.convexHull(mark, returnPoints=False))
        except cv2.error:
            return None
        if dips is None:
            continue
        count = int(np.sum(dips.reshape(-1, 4)[:, 3] >= 3 * 256))
        if count == 6:
            return "double"
        if count == 4:
            return "single"
    if len(cells) >= 2:
        return "joined"
    return None


def woods(mask):
    dots = [
        (x + w // 2, y + h // 2)
        for x, y, w, h in stats(mask)
        if x > 48 and 5 <= w <= 18 and 8 <= h <= 20
    ]
    for top in (26, 97):
        xs = sorted(x for x, y in dots if top <= y < top + 34)
        if not xs:
            continue
        if len(xs) != 4 or min(np.diff(xs)) < 13:
            return None
    if len(dots) == 8:
        return "four"
    if not dots:
        return "trees"
    return None


def inside(mask):
    cells = [
        x
        for x, y, w, h in stats(~mask)
        if 74 <= x < 145 and 46 <= y <= 72 and 6 <= w <= 20 and 10 <= h <= 26
    ]
    roof = any(
        41 <= x <= 68 and y <= 26 and w > 84 and h > 105 for x, y, w, h in stats(mask)
    )
    if not roof:
        return "loose"
    return "pairs" if len(cells) == 2 and abs(cells[0] - cells[1]) >= 25 else "loose"


def field(mask):
    # Only a continuous path across the middle band counts. Do not
    # connect the two bars through 口, 又 or either side of 田.
    zone = mask[25:97, 93:119]
    bars = np.flatnonzero(zone.all(axis=1))
    if len(bars) < 3 or bars[-1] - bars[0] < 37:
        return None
    band = zone[bars[0] : bars[-1] + 1, :]
    if band.all(0).sum() >= 3:
        return "connected"
    if not band.any(axis=1).all():
        return "separate"
    return None


def head(mask):
    marks = [h for x, y, w, h in stats(mask) if 11 <= x <= 79 and y < 26 and w >= 66]
    if len(marks) != 1:
        return None
    h = marks[0]
    if h >= 40:
        return "sweep"
    if h <= 27:
        return "claws"
    return None


def openings(mask):
    return sorted((y, x, w, h) for x, y, w, h in stats(~mask) if w >= 12 and h >= 8)


def four_cells(cells):
    """Detect two aligned pairs, e.g. inside 田 or 申."""
    if len(cells) != 4:
        return False
    grid = sorted(cells[:2], key=lambda row: row[1]) + sorted(
        cells[2:], key=lambda row: row[1]
    )
    for start in (0, 2):
        (u, x, w, h), (v, y, _, d) = grid[start : start + 2]
        if abs(u - v) > 4 or y - x < 16 or y - x - w < 2 or abs(h - d) > 5:
            return False
    for i in range(2):
        y, x, w, h = grid[i]
        t, a, b, _ = grid[i + 2]
        if abs(x - a) > 5 or abs(w - b) > 5 or not 1 <= t - y - h <= 11:
            return False
    return True


def tiers(mask):
    """Distinguish 口, two or three stacked cells and a protruding stem."""
    cells = openings(mask)
    above, below = cells[:-4], cells[-4:]
    if len(above) not in (1, 2, 3) or not four_cells(below):
        return None
    gap = below[0][0] - above[-1][0] - above[-1][3]
    if len(above) == 1:
        return "separated" if gap >= 12 else None
    y, x, w, _ = above[0]
    if not 1 <= gap <= 11 or any(
        abs(u - x) > 4 or abs(d - w) > 6 for _, u, d, _ in above
    ):
        return None
    if any(
        not 1 <= a - p - h <= 10
        for (p, _, _, h), (a, _, _, _) in itertools.pairwise(above)
    ):
        return None
    if len(above) == 2:
        return "two-cells"
    mid = x + w // 2
    peak = int(mask[: max(0, y - 7), mid - 4 : mid + 4].any(axis=1).sum())
    if peak >= 8:
        return "post-joined"
    if peak <= 2:
        return "three-cells"
    return None


def stem(mask):
    """Look for the through-stroke and either four counters or detached sides."""
    cells = openings(mask)
    if not mask[31:139, 90:130].all(axis=0).any():
        return None
    if four_cells(cells):
        return "closed"
    if not cells:
        blocks = [(x, w) for x, y, w, h in stats(mask) if x >= 68 and h >= 79]
        if len(blocks) == 3:
            a, b, c = sorted(blocks)
            if a[1] >= 17 and b[1] <= 22 and c[1] >= 17 and a[0] + a[1] < b[0]:
                return "open"
    return None


def bars(mask):
    """㔴 has two windows under 田, one tall window, or a gap at the top."""
    cells = [c for c in openings(mask) if 32 <= c[0] <= 102 and 47 <= c[1] < 115]
    if not four_cells(cells[:4]):
        return None
    lower = cells[4:]
    if any(not (63 <= x <= 89 and w >= 19) for _, x, w, _ in lower):
        return None
    if len(lower) == 2 and 1 <= lower[1][0] - lower[0][0] - lower[0][3] <= 10:
        return "continuous"
    if len(lower) == 1:
        y, _, _, h = lower[0]
        if h >= 23 and y <= 88:
            return "broken"
        if h <= 18 and y >= 91:
            return "gap"
    return None


def cave(mask):
    """Distinguish a roof with an upright from a dot, then inspect 八."""
    cap = figure_posts.mark(mask, 112, 40)
    if not cap:
        return None
    # A third form has a dot above and a short horizontal on the right.
    yy, xx = np.diff(np.pad(mask[59:85, 76:150], ((0, 0), (1, 1))), axis=1).nonzero()
    widths = xx[1::2] - xx[::2]
    count = int(np.count_nonzero(widths >= 26))
    if count >= 3 and count <= 9:
        return cap + "-bar"
    if count == 0 and len(yy):
        return cap + "-plain"
    return None


def observe(image, name):
    probe = {
        "hole-bar": cave,
        "tiers-detached": tiers,
        "tiers-three": tiers,
        "tiers-post": tiers,
        "stem-closed": stem,
        "stem-open": stem,
        "bars-continuous": bars,
        "bars-broken": bars,
        "woods-four": woods,
        "cloth-roof": inside,
        "field-joined": field,
        "slants-two": crossings,
        "slants-joined": crossings,
        "top-sweep": head,
        "top-claws": head,
    }[name]
    value = probe(image >= 100)
    if value and value == probe(image >= 150):
        return value
    return None
