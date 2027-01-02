"""Local observations for the MJ proof sheet, independent of the design sources.

A 160 ppem impression with 4 px padding and baseline 145 is shared by all
families. The windows below are only meaningful for the indicated arrangements.
None of the functions generates outlines, reads donor CIDs, or falls back to a
different figure. An ambiguous measurement returns None for visual review.
"""

from __future__ import annotations

import itertools

import cv2
import numpy as np
from noto_parts import check

from . import (
    figure_bend,
    figure_birds,
    figure_blue,
    figure_boats,
    figure_bow,
    figure_bridges,
    figure_chives,
    figure_edges,
    figure_feathers,
    figure_fold,
    figure_food,
    figure_frames,
    figure_frog,
    figure_garments,
    figure_grass,
    figure_hemp,
    figure_hundreds,
    figure_inside,
    figure_left,
    figure_loops,
    figure_marks,
    figure_months,
    figure_moves,
    figure_paces,
    figure_paired,
    figure_pairs,
    figure_panels,
    figure_posts,
    figure_retainers,
    figure_right,
    figure_roofs,
    figure_slant,
    figure_smallforms,
    figure_speech,
    figure_turtle,
    figure_vessel,
    figure_walk,
    figure_zhou,
)

# top, bottom and right of the region containing the left end of the stroke.
# 廴 starts the second stroke significantly lower than the first three forms.
BRANCHES = {
    "乂": (15, 68, 61),
    "刄": (42, 89, 57),
    "夊": (22, 68, 54),
    "廴": (84, 127, 44),
}
# left, top, right, bottom, minimum run, and expected count
HORIZONTALS = {
    "brush-over-knives": (55, 10, 158, 113, 57, 4),
    "brush": (55, 10, 153, 116, 48, 5),
    "brush-under-grass": (10, 44, 156, 117, 64, 5),
    "post": (60, 14, 138, 141, 40, 4),
    "two-bars": (4, 12, 162, 90, 76, 2),
}
CAPS = {
    #     centre, y0, y1, bottom, smallest outer span
    "right": (112, 7, 38, 80, 46),
    "left": (45, 7, 38, 80, 43),
    "top": (84, 7, 38, 81, 77),
    "lower": (84, 38, 74, 104, 71),
    "eaves": (84, 42, 62, 95, 70),
    "nested": (107, 61, 81, 113, 44),
    "gate": (84, 62, 81, 113, 56),
    "covered": (108, 43, 72, 103, 53),
    "hair": (84, 59, 88, 119, 77),
    "box": (84, 8, 38, 115, 40),
    "under": (106, 49, 81, 97, 51),
    "tall": (84, 7, 35, 120, 80),
    "side": (117, 7, 34, 125, 53),
}

CAP_PROBES = {
    f"cap-{region}-{style}": style for region in CAPS for style in ("full", "free")
}
STACKS = {"stack-right": 108, "stack-left": 60, "stack-centre": 84}
EXPECTED = {
    "wind-pair": "clear",
    **figure_grass.EXPECTED,
    **figure_frames.EXPECTED,
    **figure_speech.EXPECTED,
    **figure_walk.EXPECTED,
    **figure_roofs.EXPECTED,
    **figure_bend.EXPECTED,
    **figure_zhou.EXPECTED,
    **figure_birds.EXPECTED,
    **figure_turtle.EXPECTED,
    **figure_inside.EXPECTED,
    **figure_edges.EXPECTED,
    **figure_pairs.EXPECTED,
    **figure_frog.EXPECTED,
    **figure_bow.EXPECTED,
    **figure_loops.EXPECTED,
    **figure_fold.EXPECTED,
    **figure_moves.EXPECTED,
    **figure_retainers.EXPECTED,
    **figure_smallforms.EXPECTED,
    **figure_paces.EXPECTED,
    **figure_paired.EXPECTED,
    **figure_months.EXPECTED,
    **figure_feathers.EXPECTED,
    **figure_boats.EXPECTED,
    **figure_blue.EXPECTED,
    **figure_chives.EXPECTED,
    **figure_bridges.EXPECTED,
    **figure_marks.EXPECTED,
    **figure_right.EXPECTED,
    **figure_hundreds.EXPECTED,
    **figure_left.EXPECTED,
    **figure_garments.EXPECTED,
    **figure_vessel.EXPECTED,
    **figure_food.EXPECTED,
    **figure_hemp.EXPECTED,
    **figure_posts.EXPECTED,
    **figure_slant.EXPECTED,
    "wan-diagonal": "diagonal",
    "wan-vertical": "vertical",
    "paired-mouths": "2",
    "white-centre": "2",
    "standing-boxes": "stop",
    "wan-rice": "rice",
    "wan-crown": "separate",
    "short-bar": "short",
    **{k: ("8" if k == "dots-double" else "4") for k in figure_panels.PANELS},
    **{name: "5" for name in STACKS},
    **CAP_PROBES,
    "tile-closed": "closed",
    "tile-open": "open",
    "tile-curved": "curved",
    "tile-flat": "flat",
    "sweep-right": "left",
    "sweep-centre": "left",
    "left-branch": "present",
    "no-left-branch": "absent",
    "evening": "bar",
    "inner-mouth": "box",
    "two-crosses": "separate",
    "king": "absent",
    "bends": "folded",
    **{name: str(limits[-1]) for name, limits in HORIZONTALS.items()},
}
NAMES = {
    "wind-pair": "風の虫の左右の空き",
    **figure_grass.NAMES,
    **figure_frames.NAMES,
    **figure_speech.NAMES,
    **figure_walk.NAMES,
    **figure_roofs.NAMES,
    **figure_bend.NAMES,
    **figure_zhou.NAMES,
    **figure_birds.NAMES,
    **figure_turtle.NAMES,
    **figure_inside.NAMES,
    **figure_edges.NAMES,
    **figure_pairs.NAMES,
    **figure_frog.NAMES,
    **figure_bow.NAMES,
    **figure_loops.NAMES,
    **figure_fold.NAMES,
    **figure_moves.NAMES,
    **figure_retainers.NAMES,
    **figure_smallforms.NAMES,
    **figure_paces.NAMES,
    **figure_paired.NAMES,
    **figure_months.NAMES,
    **figure_feathers.NAMES,
    **figure_boats.NAMES,
    **figure_blue.NAMES,
    **figure_chives.NAMES,
    **figure_bridges.NAMES,
    **figure_marks.NAMES,
    **figure_right.NAMES,
    **figure_hundreds.NAMES,
    **figure_left.NAMES,
    **figure_garments.NAMES,
    **figure_vessel.NAMES,
    **figure_food.NAMES,
    **figure_hemp.NAMES,
    **figure_posts.NAMES,
    **figure_slant.NAMES,
    "wan-diagonal": "萬の下の中央",
    "wan-vertical": "萬の下の中央",
    "paired-mouths": "冖の下に並ぶ口",
    "white-centre": "白の中の空間",
    "standing-boxes": "𠶷の中央",
    "wan-rice": "萬の下",
    "wan-crown": "萬の草冠",
    "short-bar": "囲みの横画",
    **{k: "囲みの交差の周囲" for k in figure_panels.PANELS},
    **{name: "鹵と凵の間の横画" for name in STACKS},
    **{k: "中の横画二本" for k in CAP_PROBES},
    "tile-closed": "瓦の下の接続",
    "tile-open": "瓦の下の接続",
    "tile-curved": "瓦の右脚",
    "tile-flat": "瓦の右脚",
    "sweep-right": "隹の短い画",
    "sweep-centre": "隹の短い画",
    "left-branch": "左の払い",
    "no-left-branch": "左の払い",
    "evening": "夕の横画",
    "inner-mouth": "同の内側",
    "two-crosses": "華の中段",
    "king": "王の右下の独立点",
    "bends": "月の右の二画",
    "brush": "聿の横画",
    "brush-over-knives": "刀二つの上の横画",
    "brush-under-grass": "聿の横画",
    "post": "右に向かう横画",
    "two-bars": "上部の横画",
}
VALUES = {
    "two-dots": "二点",
    "mixed": "上に点、下に右上がりの横画",
    "rising": "右上がり",
    "rise": "右上がり",
    "cross": "交差",
    "plain": "なし",
    "apart": "離す",
    "meet": "接する",
    "single": "一つ",
    "pair": "二つ",
    "sides": "両側",
    "through": "貫通",
    "stems": "縦画",
    "turned": "折り返す",
    "fall": "右下がり",
    "level": "水平",
    "one": "一つ",
    "tier": "一段",
    "span": "一続き",
    "loop": "儿",
    "trees": "木が二つ",
    "split": "分離",
    "extend": "突き出す",
    "tiers": "段を通す",
    "legs": "脚",
    "three": "三つ",
    "post": "縦画",
    "diagonals": "斜めの二画",
    "stroke": "一画",
    "slope": "斜め",
    "part": "一部",
    "fold": "折れる",
    "higher": "高い",
    "join": "つなぐ",
    "fork": "二股",
    "brief": "短い",
    "raised": "上げる",
    "low": "低い",
    "ends": "横画の上で止める",
    "bulb": "左は下が太い点",
    "bars": "横画二本",
    "posts": "縦画二本を通す",
    "slanted": "斜めの二画を通す",
    "droplet": "点あり",
    "corner": "折れ",
    "hook": "はねあり",
    "drop": "はねなし",
    "stem": "縦画",
    "dots": "三点",
    "clear": "両側5px以上",
    "tight": "5px未満あり",
    "eight": "八",
    "horns": "丷",
    "horizontal": "横画",
    "dot": "点",
    "top3": "縦画と横画三本",
    "top4": "縦画と横画四本",
    "diagonal": "左斜め",
    "out": "横画を出す",
    "flush": "横画を出さない",
    "stopped": "左右の縦画で止める",
    "stop": "下の口の上端で止まる",
    "extra": "横画が多い",
    "long": "下の口まで入る",
    "gap": "下の口に届かない",
    "rice": "田",
    "sun": "日または曰",
    "short": "右端を離す",
    "full": "両端をつなぐ",
    "free": "両端を離す",
    "partial": "一部だけつなぐ",
    "closed": "つなぐ",
    "open": "離す",
    "curved": "斜め",
    "flat": "水平",
    "left": "左払い",
    "right": "右下がり",
    "present": "あり",
    "absent": "なし",
    "bar": "あり",
    "no-bar": "なし",
    "box": "小さい囲みあり",
    "no-box": "囲みなし",
    "middle": "中央",
    "bottom": "下",
    "separate": "分離",
    "joined": "連続",
    "folded": "折れ",
    "vertical": "縦",
}


def runs(row, width=1):
    """Closed integer intervals of ink in one row."""
    indices = np.flatnonzero(np.diff(np.r_[False, row, False].astype(np.int8)))
    return [(int(x), int(y) - 1) for x, y in indices.reshape(-1, 2) if y - x >= width]


def short_stroke(ink, centre):
    """Estimate slant immediately above the first horizontal of 隹 under 艹.

    Find the vertical through the horizontal before following the short
    stroke. Counting the closest mark to a fixed x instead can select the
    other slant or a stem of the crown, e.g. for 彠.
    """
    bar = next(
        (
            (y, l, r)
            for y in range(41, 64)
            for l, r in runs(ink[y], 37)
            if l + 9 <= centre < r - 14
        ),
        None,
    )
    if bar is None:
        return None
    y, left, right = bar
    stems = runs(ink[y : y + 30].sum(axis=0) >= 29, 4)
    centres = [(l + r) / 2 for l, r in stems if abs(l + r - left - right) < 34]
    if len(centres) != 1:
        return None
    x = centres[0]
    points = []
    for j in range(y - 14, y):
        spans = [
            (abs((l + r) / 2 - x), l, r)
            for l, r in runs(ink[j], 2)
            if abs((l + r) / 2 - x) <= 13 and l > x - 20 and r < x + 24
        ]
        if not spans:
            continue
        _, l, r = min(spans)
        if points and (
            j - points[-1][0] > 2
            or abs(l - points[-1][1]) > 6
            or abs(r - points[-1][2]) > 10
        ):
            points = []
        points.append((j, l, r))
    if len(points) < 7:
        return None
    # Compare the mean of four midpoints at each end in eighth-pixels.
    delta = sum(l + r for j, l, r in points[:4]) - sum(l + r for j, l, r in points[-4:])
    if abs(delta) < 12:
        return None
    return "left" if delta > 0 else "right"


def branch(ink, component):
    """Look for a downward-opening fork at the beginning of the stroke."""
    check(component in BRANCHES, "Unknown branch placement")
    top, bottom, right = BRANCHES[component]
    area = ink[top:bottom, :right]
    if area.sum() < 40:
        return None
    joints = splits = 0
    for y, row in enumerate(area):
        spans = runs(row, 3)
        if len(spans) < 2 or y < 3:
            continue
        end, start = spans[0][1], spans[1][0]
        if not 2 <= start - end <= 18:
            continue
        splits += 1
        if np.any(np.all(area[max(0, y - 14) : y - 1, end - 1 : start + 2], axis=1)):
            joints += 1
    if joints >= 3:
        return "present"
    return None if splits else "absent"


def horizontal_bands(ink, window):
    x, y, r, b, limit = window[:5]
    rows = [bool(runs(row, limit)) for row in ink[y:b, x:r]]
    return len(runs(rows))


def double_fold(ink):
    """Two closely spaced strokes, each turning left before returning right."""
    tracks = []
    for y in (89, 94, 109, 114, 134, 139):
        edges = [l for l, r in runs(ink[y], 3) if 56 <= l < 110]
        if len(edges) != 2:
            return None
        tracks.append(edges)
    upper, middle, lower = np.array(tracks).reshape(3, 2, 2).sum(axis=1)
    moves = np.stack((upper - middle, lower - middle))
    if moves.min() >= 6:
        return "folded"
    if np.abs(moves).max() <= 3:
        return "vertical"
    return None


def tile_join(ink):
    """Look for a counter below the dot in a right-hand 瓦.

    A heavy dot can meet both sides of the bowl. Count the bottom
    space only, so the additional white space above it is harmless.
    """
    boxes = cv2.connectedComponentsWithStats((~ink).astype(np.uint8), connectivity=4)[2]
    n = sum(
        64 <= x <= 131
        and 116 <= x + w <= 158
        and 28 <= y <= 105
        and 12 <= w <= 61
        and h >= 26
        and 116 <= y + h <= 153
        for x, y, w, h, _ in boxes[1:]
    )
    return "closed" if n == 1 else "open" if n == 0 else None


def tile_leg(ink):
    """A level terminal leaves a wider run near the bottom of the leg."""
    ys = np.flatnonzero(ink[:, 128:].any(axis=1))
    if not len(ys) or not 130 <= ys[-1] <= 165:
        return None
    width = max(
        (
            r - l + 1
            for y in range(ys[-1] - 4, ys[-1] + 1)
            for l, r in runs(ink[y, 109:])
            if r >= 20
        ),
        default=0,
    )
    if 8 <= width <= 20:
        return "curved"
    if 23 <= width <= 41:
        return "flat"
    return None


def inner_bars(ink, region):
    """Check the four ends of the horizontal strokes in 冃 and 日.

    Locate the roof first. The median run in each of the next two
    horizontal bands shows whether it extends into the upright on each
    side. Taking the widest row instead can count a serif. For the narrow
    目 inside 𦥷 a short one-sided mark may miss the centre entirely, so
    look across the whole cavity between the two uprights.
    """
    centre, top, bottom, limit, width = CAPS[region]
    roofs = [
        (y, l, r)
        for y in range(top, bottom)
        for l, r in runs(ink[y], width)
        if l + 16 <= centre <= r - 16
    ]
    if not roofs:
        return None
    y = roofs[0][0]
    _, l, r = max(
        (row for row in roofs if row[0] <= y + 2), key=lambda row: row[2] - row[1]
    )
    if region == "box":
        x = centre
        mid = y + 55
    else:
        x = round((l + r) / 2)
        bands = runs(ink[y:limit, x - 6 : x + 7].all(axis=1))
        if len(bands) < 3:
            return None
        mid = y + bands[2][0] + 1
    posts = runs(ink[y + 2 : mid].all(axis=0), 4)
    gap = next(
        ((a + 1, b - 1) for (_, a), (b, _) in itertools.pairwise(posts) if a < x < b),
        None,
    )
    if gap is None:
        return None
    lo, hi = gap
    if x - lo < 9 or hi - x < 9 or lo < l - 3 or hi > r + 3:
        return None
    if region == "box":
        bands = runs(ink[y:limit, lo + 1 : hi].sum(axis=1) >= 11)
        if len(bands) < 3:
            return None
    ends = []
    for a, b in bands[1:3]:
        spans = [
            (j, k)
            for row in ink[y + a : y + b + 1]
            for j, k in runs(row, 11)
            if k >= lo + 10 and j <= hi - 10
        ]
        if not spans:
            return None
        left, right = np.median(spans, axis=0)
        ends.extend((left <= lo - 1, right >= hi + 1))
    return "full" if all(ends) else "partial" if any(ends) else "free"


def stacked_boxes(ink, centre):
    """Count bands crossing the two boxes, excluding the top and bottom rails.

    A 日 above 口 contributes five. 口 over 口 contributes four and
    昌 contributes six. A hand correction to 曰 still counts five:
    evaluate the end of its short stroke separately.
    """
    bands = []
    for top, bottom in runs(ink[:, centre - 8 : centre + 9].all(axis=1)):
        if bottom < 60:
            continue
        width, y = max(
            (r - l + 1, y)
            for y in range(top, bottom + 1)
            for l, r in runs(ink[y])
            if l < centre < r
        )
        bands.append((width, y, bottom - top + 1))
    start = max((t for t in bands if 65 <= t[1] <= 99), default=(0,))
    floor = max((t for t in bands if 134 <= t[1] <= 157), default=(0,))
    if min(start[0], floor[0]) < 62:
        return None
    middle = [(w, h) for w, y, h in bands if start[1] < y < floor[1]]
    if not middle or any(w < 26 or h > 12 for w, h in middle):
        return None
    return str(len(middle))


def holes(ink):
    cells = cv2.connectedComponentsWithStats((~ink).astype(np.uint8), connectivity=4)[2]
    return [tuple(map(int, q[:4])) for q in cells[1:] if q[-1] >= 40 and q[0] > 0]


def wind_pair(ink):
    """Flag unusually narrow counters in the left part of 風.

    An optical warning for the Regular proof. Heavier weights may legitimately
    leave less than five pixels at 160 ppem.
    """
    stats = cv2.connectedComponentsWithStats(np.uint8(~ink), connectivity=4)[2]
    boxes = [
        (x, y, w, h)
        for x, y, w, h, n in stats.tolist()[1:]
        if 16 <= x <= 65 and 2 <= w <= 17 and 10 <= h <= 49 and n >= w * h * 0.85
    ]
    pairs = [
        min(w, v)
        for x, y, w, h in boxes
        for a, b, v, k in boxes
        if 3 <= a - (x + w) <= 17 and abs(b - y) <= 3 and abs((b + k) - (y + h)) <= 3
    ]
    if len(pairs) != 1:
        return None
    return "clear" if pairs[0] >= 5 else "tight"


def standing_boxes(ink):
    """Look for 中 above 口. Inspect both ends of the common stem.

    Two more counters suggest 申. Only call a gap when there is a complete
    break in the stroke. A slanted or offset stem needs visual checking.
    """
    spaces = holes(ink)
    lower = [
        (x, y, w, h)
        for x, y, w, h in spaces
        if 81 <= y <= 141 and 42 <= w <= 117 and 5 <= h <= 40
    ]
    if len(lower) != 1:
        return None
    x, y, w, h = lower[0]
    upper = sorted(
        (u, v, r, b)
        for u, v, r, b in spaces
        if 52 <= v and v + b < y - 4 and y - v - b <= 46 and 10 <= r <= 49 and b >= 5
    )
    if len(upper) == 4:
        return "extra"
    if len(upper) != 2:
        return None
    (left, t, a, _), (r, q, _, _) = upper
    if abs(t - q) > 3 or not 3 <= r - left - a <= 18 or not x < left + a < r < x + w:
        return None
    if ink[y + 1 : y + h - 1, left + a : r].any():
        return "long"
    strip = ink[min(t, q) : y, left + a : r]
    if strip.all(0).any():
        return "stop"
    if not strip.any(1).all():
        return "gap"
    return None


def wan_rice(ink):
    """The bottom of 𨙗 has two pairs of counters, not a single stack."""
    lower = [
        (x, y, w, h)
        for x, y, w, h in holes(ink)
        if 104 <= y <= 137 and x >= 53 and x + w <= 149 and 11 <= w and 3 <= h <= 20
    ]
    if len(lower) == 4:
        a, b, c, d = sorted(lower)
        if (
            abs(a[0] - b[0]) + abs(c[0] - d[0]) < 7
            and abs(a[1] - c[1]) + abs(b[1] - d[1]) < 7
        ):
            return "rice"
    if len(lower) == 2 and all(s[2] >= 40 for s in lower):
        return "sun"
    return None


def short_bar(ink):
    """An open right end leaves one white area surrounding the middle bar."""
    upper = [
        (x, y, w, h)
        for x, y, w, h in holes(ink)
        if 24 <= y <= 60 and 25 <= x <= 80 and w >= 38
    ]
    if len(upper) == 2:
        return "joined"
    if len(upper) != 1:
        return None
    x, y, w, h = upper[0]
    widths = ink[y + 2 : y + h - 2, x : x + w].sum(axis=1)
    if (widths > w * 0.61).sum() >= 2:
        return "short"
    return None


def wan_crown(ink):
    """Stop at the first long horizontal on the right, above the top of 禺."""
    values = []
    for row in ink[15:36]:
        spans = runs(row, 27)
        if any(x < 70 and r >= 140 for x, r in spans):
            values.append("joined")
        elif len(spans) == 2:
            (left, u), (v, r) = spans
            if left < 70 < u < 114 and 100 <= v < r and r >= 139 and v - u > 1:
                values.append("separate")
    return values[0] if len(values) >= 2 and values[0] == values[1] else None


def paired_mouths(ink):
    """Count adjacent windows under 冖. A divot in a stroke does not count."""
    windows = sorted(
        (x, y, w, h)
        for x, y, w, h in holes(ink)
        if 54 <= y <= 78 and 13 <= w <= 36 and 4 <= h <= 18
    )
    if len(windows) not in (2, 3):
        return None
    if windows[0][0] > 58 or windows[-1][0] < 86:
        return None
    if any(abs(y - windows[0][1]) > 5 for _, y, _, _ in windows):
        return None
    return str(len(windows))


def white_centre(ink):
    """Look for 白, not 目, between the two sides of 臼."""
    windows = sorted(
        (y, x)
        for x, y, w, h in holes(ink)
        if 56 <= y < 101 and 103 <= x <= 120 and 7 <= w <= 22 and 4 <= h <= 21
    )
    if len(windows) not in (2, 3):
        return None
    if any(abs(x - windows[0][1]) > 4 for _, x in windows):
        return None
    return str(len(windows))


BOXES = {
    "paired-mouths": paired_mouths,
    "white-centre": white_centre,
    "standing-boxes": standing_boxes,
    "wan-rice": wan_rice,
    "wan-crown": wan_crown,
    "short-bar": short_bar,
}


def observe(name, component, image):
    check(image.shape == (168, 168), "Unexpected probe size")
    ink = image >= 90
    if not ink.any():
        return None
    if name == "wind-pair":
        result = wind_pair(image >= 119)
        return result if result == wind_pair(image >= 145) else None
    if name in figure_bend.EXPECTED:
        return figure_bend.observe(image, name)
    if name in figure_frog.EXPECTED:
        return figure_frog.observe(image, name)
    if name in figure_bow.EXPECTED:
        return figure_bow.observe(image, name)
    if name in figure_loops.EXPECTED:
        return figure_loops.observe(image, name)
    if name in figure_fold.EXPECTED:
        return figure_fold.observe(image, name)
    if name in figure_moves.EXPECTED:
        return figure_moves.observe(image, name)
    if name in figure_retainers.EXPECTED:
        return figure_retainers.observe(image, name)
    if name in figure_smallforms.EXPECTED:
        return figure_smallforms.observe(image, name)
    if name in figure_paces.EXPECTED:
        return figure_paces.observe(image, name)
    if name in figure_paired.EXPECTED:
        return figure_paired.observe(image, name)
    if name in figure_months.EXPECTED:
        return figure_months.observe(image, name)
    if name in figure_feathers.EXPECTED:
        return figure_feathers.observe(image, name)
    if name in figure_boats.EXPECTED:
        return figure_boats.observe(image, name)
    if name in figure_blue.EXPECTED:
        return figure_blue.observe(image, name)
    if name in figure_garments.EXPECTED:
        return figure_garments.observe(image, name)
    if name in figure_marks.EXPECTED:
        return figure_marks.observe(image, name)
    if name in figure_bridges.EXPECTED:
        return figure_bridges.observe(image, name)
    if name in figure_right.EXPECTED:
        return figure_right.observe(image, name)
    if name in figure_hundreds.EXPECTED:
        return figure_hundreds.observe(image, name)
    if name in figure_left.SIDES:
        from .components import recognizer

        found = recognizer.read(image)
        return found.shape.left if found else None
    if name in figure_left.EXPECTED:
        return figure_left.observe(image)
    if name in figure_chives.EXPECTED:
        return figure_chives.observe(image, name)
    if name in figure_vessel.EXPECTED:
        return figure_vessel.observe(image, name)
    if name in figure_pairs.EXPECTED:
        return figure_pairs.observe(image, name)
    if name in figure_edges.EXPECTED:
        return figure_edges.observe(image, name)
    if name in figure_inside.EXPECTED:
        return figure_inside.observe(image, name)
    if name in figure_turtle.EXPECTED:
        return figure_turtle.observe(image, name)
    if name in figure_birds.EXPECTED:
        return figure_birds.observe(image, name)
    if name in figure_zhou.EXPECTED:
        return figure_zhou.observe(image, name)
    if name in figure_food.EXPECTED:
        return figure_food.observe(image, name)
    if name in figure_hemp.EXPECTED:
        return figure_hemp.observe(image, name)
    if name in figure_posts.EXPECTED:
        return figure_posts.observe(image, name)
    if name in figure_slant.EXPECTED:
        return figure_slant.observe(image, name)
    if name in figure_roofs.EXPECTED:
        return figure_roofs.observe(image, name)
    if name in figure_walk.EXPECTED:
        return figure_walk.observe(image, name)
    if name in figure_speech.EXPECTED:
        return figure_speech.observe(image, name)
    if name in figure_frames.EXPECTED:
        return figure_frames.classify(image, name.split("-")[1])
    if name in ("wan-diagonal", "wan-vertical"):
        return figure_frames.central(image)
    if name in figure_grass.EXPECTED:
        return figure_grass.classify(image, name.split("-")[1])
    if name in BOXES:
        result = BOXES[name](ink)
        return result if result == BOXES[name](image >= 180) else None
    if name in figure_panels.PANELS:
        return figure_panels.measure(image, name)
    if name in STACKS:
        result = stacked_boxes(ink, STACKS[name])
        return result if result == stacked_boxes(image >= 180, STACKS[name]) else None
    if name in CAP_PROBES:
        region = name.split("-")[1]
        value = inner_bars(ink, region)
        return value if value == inner_bars(image >= 180, region) else None
    if name in ("tile-closed", "tile-open", "tile-flat", "tile-curved"):
        if sum(len(runs(row[81:], 3)) >= 2 for row in ink[78:126]) < 24:
            return None
        # Marginal touch at one threshold is inconclusive.
        probe = tile_join if name in ("tile-closed", "tile-open") else tile_leg
        result = probe(ink)
        return result if result == probe(image >= 180) else None
    if name in HORIZONTALS:
        count = horizontal_bands(ink, HORIZONTALS[name])
        return str(count) if count else None
    if name in ("sweep-right", "sweep-centre"):
        return short_stroke(image >= 88, 109 if name == "sweep-right" else 85)
    if name in ("left-branch", "no-left-branch"):
        return branch(ink, component)
    if name == "evening":
        # The 夕 in 繇 has a horizontal at its top. An oblique stroke in
        # place of 夕 can cut through a row too, but for a shorter span.
        n = horizontal_bands(ink, (49, 28, 100, 44, 33))
        return "bar" if n == 1 else "no-bar" if not n else None
    if name == "inner-mouth":
        white = cv2.connectedComponentsWithStats(
            (~ink).astype(np.uint8), connectivity=4
        )[2]
        matches = sum(
            81 <= x + w / 2 <= 101
            and 57 <= y + h / 2 <= 78
            and 6 <= w <= 16
            and 6 <= h <= 18
            for x, y, w, h, _ in white[1:]
        )
        return "box" if matches == 1 else "no-box" if not matches else None
    if name == "two-crosses":
        return "joined" if horizontal_bands(ink, (70, 70, 149, 102, 63)) else "separate"
    if name == "king":
        marks = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)[
            2
        ]
        matches = sum(
            88 <= x + w / 2 <= 117
            and 118 <= y + h / 2 <= 148
            and 8 <= w <= 32
            and 8 <= h <= 30
            for x, y, w, h, _ in marks[1:]
        )
        return "present" if matches else "absent"
    if name == "bends":
        return double_fold(ink)
    raise ValueError(f"Unknown probe {name}")
