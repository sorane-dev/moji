"""The left edge of 冂 in the lower half of 禺 and 萬.

The top left of the box either meets the horizontal flush or crosses
it. To keep e.g. 萬, 勱 and the compressed 禺 in 爡 distinct we work on
the actual frame and its counter after fitting. Offsets are in the
original 1000-em of Noto Serif JP Regular.
"""

from __future__ import annotations

from noto_parts import check, rings

from ..geometry import verify_geometry
from ..static import SCALE
from .crowns import adjust, contours, set_contours


def end_slope(noto):
    name = "cid61293"
    check(noto.getBestCmap()[ord("𨭬")] == name, "Unexpected frame source")
    p = rings(noto.getGlyphSet()[name])[5]
    pts = tuple(op[1][0] for op in p[9:13])
    check(
        pts == ((413, 277), (359, 277), (368, 248), (413, 248)),
        "Frame terminal changed",
    )
    return pts[2][0] - pts[1][0]


def edit(path, j, extent, move, slope):
    """Cut or extend the horizontal. Keep the descending stem vertical."""
    check(0 <= j < len(path) and 0 <= move <= 46, "Invalid corner adjustment")
    if not extent:
        check(not move and j + 5 < len(path), "Missing frame corner")
        (x, y), a = path[j]
        (r, l), b = path[j + 1]
        (u, m), c = path[j + 2]
        (s, t), d = path[j + 3]
        (e, v), f = path[j + 4]
        check(
            a & b & c & d & f & 1
            and e == s == x
            and u < r < x
            and l == y < m == t < v
            and v - t <= 52 * SCALE
            and x - u < 81 * SCALE,
            "Unexpected frame extension",
        )
        return path[:j] + path[j + 4 :]
    check(27 <= extent <= 63 and j + 1 < len(path), "Invalid terminal width")
    (x, y), a = path[j]
    (r, top), b = path[j + 1]
    check(
        a & b & 1 and x < r and 10 * SCALE < y - top < 47 * SCALE,
        "Unexpected top of frame",
    )
    # A couple of donors have an explicit on-curve point at the junction.
    start = j - 1 if path[j - 1][0] == (x, top) else j
    (base, z), c = path[start - 1]
    check(
        c & 1 and base == x and top - z > 109 * SCALE, "Unexpected left side of frame"
    )
    dx = round(move * SCALE)
    if dx:
        (right, low), d = path[start - 7]
        check(
            d & 1
            and path[start - 6][0][0] == right
            and 41 * SCALE < right - x < 73 * SCALE
            and 16 * SCALE < top - low < 37 * SCALE,
            "Unexpected counter of frame",
        )
        # Keep the tip of the rising stroke off the upright, especially
        # when 厂 restricts the width available for the left side.
        tip = min(range(start - 13, start - 8), key=lambda k: path[k][0][0])
        (t, h), f = path[tip]
        check(f & 1 and t > right and h < low, "Unexpected rising stroke")
        extra = max(0, right + dx + round(18 * SCALE) - t)
        if extra:
            for k in range(tip - 4, tip + 1):
                (u, v), f = path[k]
                path[k] = ((u + extra, v), f)
            for k in range(tip + 1, start - 8):
                (u, v), f = path[k]
                path[k] = (
                    (u + round(extra * (start - 8 - k) / (start - 8 - tip)), v),
                    f,
                )
        for k in range(start - 7, j + 1):
            (u, v), f = path[k]
            path[k] = ((u + dx, v), f)
        path[j + 1] = ((r + round(dx * 0.78), top), b)
    else:
        low = path[start - 7][0][1]
        if not 16 * SCALE < top - low < 37 * SCALE:
            # In 爡 the left leg meets the 口. The lower edge of the
            # horizontal belongs to the counter.
            low = top - round(30 * SCALE)
    x += dx
    left = x - round(extent * SCALE)
    return (
        path[:start]
        + [
            ((x, low), 1),
            ((left + round(slope * SCALE), low), 1),
            ((left, top), 1),
            ((x, top), 1),
        ]
        + path[j:]
    )


def separate_insect(outer, inner):
    """Restore two gaps where both legs of 萬 touched 虫 in 囆 and 爡."""
    check(
        len(outer) in (92, 93)
        and len(inner) in (36, 37)
        and all(outer[k][1] & 1 for k in [5, 6, 9, 10, 11, 45, 50, 51])
        and all(inner[k][1] & 1 for k in [6, 7, -7, -6, -3]),
        "Unexpected join at 虫",
    )

    def shift(item, dx, dy):
        (x, y), flag = item
        return ((x + round(dx * SCALE), y + round(dy * SCALE)), flag)

    lower = (
        outer[51:]
        + outer[:6]
        + [shift(outer[6], 0, -6)]
        + inner[-3:]
        + inner[:6]
        + [shift(inner[6], -10, -8)]
    )
    upper = (
        [shift(pt, 0, 25) for pt in outer[7:11]]
        + outer[11:47]
        + [shift(pt, 0, 16) for pt in outer[47:50]]
        + [shift(inner[7], 9, 16)]
        + inner[9:-6]
        + [shift(inner[-6], 0, 25), shift(inner[-5], 0, 25)]
    )
    return upper, lower


def change(g, k, j, extent, move, slope, hand=False):
    paths = list(contours(g))
    check(0 <= k < len(paths), "Missing frame")
    if j == 11 and extent:
        paths[k], paths[k + 2] = separate_insect(paths[k], paths[k + 2])
        j = 4
    paths[k] = edit(paths[k], j, extent, move, slope)
    if hand:
        # In 𢺉 shorten the end of the rising stroke on 扌.
        for t in (11, 12):
            (u, v), f = paths[0][t]
            check(
                f & 1
                and 299 * SCALE < u < 352 * SCALE
                and 399 * SCALE < v < 470 * SCALE,
                "Unexpected hand",
            )
            paths[0][t] = ((u - round(23 * SCALE), v - round(13 * SCALE)), f)
    result = set_contours(g, paths)
    verify_geometry(result)
    return result


def apply(plan, rows, noto):
    slope = end_slope(noto)

    def transform(row, key, glyph):
        extent = int(row["extent"])
        k, j = int(row["ring"]), int(row["index"])
        hand = key == (ord("𢺉"),)
        result = change(glyph, k, j, extent, int(row["move"]), slope, hand)
        label = (
            "冂の横画を左に出す、𨭬 JP cid61293"
            if extent
            else "冂の横画を左の縦画で止める"
        )
        if extent and j == 11:
            label += "。下の虫と離す"
        if hand:
            label += "。手偏の払いを短くする"
        return result, label

    return adjust(plan, rows, transform)
