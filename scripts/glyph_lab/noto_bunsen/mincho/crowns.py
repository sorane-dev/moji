"""Separate the two crosses at the head of registered Regular forms.

One style of 艹 has two independent 十 shapes and a serif projecting
from each of them. This differs from the open middle in 卝. Work on
the restored TrueType outlines so that fitted and regional drawings
can use the same operation. The table is specific to the pinned fonts.
"""

from __future__ import annotations

from array import array
from copy import deepcopy

from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from noto_parts import check, rings

from ..geometry import verify_geometry
from ..static import EM, ORIGIN, SCALE, assembled
from .balance import fingerprint, segments


def terminal(noto):
    """Top left 十 of 𨭬 in Noto Serif CJK JP, including the right serif."""
    name = "cid61293"
    check(noto.getBestCmap()[ord("𨭬")] == name, "Unexpected grass donor")
    left = assembled([rings(noto.getGlyphSet()[name])[4]])
    points = list(zip(left.coordinates, left.flags, strict=True))
    tip = points[-1:] + points[:9]
    check(
        len(points) == 27 and all(flag & 1 for _, flag in (tip[0], tip[-1])),
        "Changed grass terminal",
    )
    return tip


def contours(g):
    for a, b in segments(g):
        yield list(zip(g.coordinates[a:b], g.flags[a:b], strict=True))


def set_contours(g, paths):
    result = deepcopy(g)
    result.numberOfContours = len(paths)
    result.endPtsOfContours = []
    result.coordinates = GlyphCoordinates()
    result.flags = array("B")
    for path in paths:
        check(len(path) >= 3, "Short path")
        for point, flag in path:
            result.coordinates.append(point)
            result.flags.append(flag)
        result.endPtsOfContours.append(len(result.coordinates) - 1)
    result.recalcBounds(None)
    return result


def sector(path, a, b):
    """Keep an arc from a up to, but not including, b."""
    return path[a:b] if a < b else path[a:] + path[:b]


def ends(left, right, tip, gap):
    """Draw an inner serif on the left and the oblique end of the right bar."""
    (xl, low), a = left[0]
    (x2, high), b = left[-1]
    (xr, top), c = right[0]
    (x3, bottom), d = right[-1]
    check(
        a & b & c & d & 1
        and abs(high - top) < 3 * SCALE
        and abs(low - bottom) < 3 * SCALE
        and abs(xl - x2) < 46 * SCALE
        and abs(xr - x3) < 12 * SCALE
        and max(xl, x2) + gap + 29 * SCALE < min(xr, x3)
        and 12 * SCALE < high - low < 47 * SCALE,
        "Unexpected crossbar",
    )
    # Put the new terminal slightly to the right of centre to allow
    # for the taper. Do not move the strokes below either branch.
    width = round((xr - max(xl, x2) - gap) * 0.57)
    end = max(xl, x2) + width
    start = tip[0][0][0]
    peak = max(x for (x, _), _ in tip)
    base = tip[-1][0][1]
    shoulder = tip[0][0][1]
    span = min(round(width * 0.85), peak - start)
    for (x, y), flag in tip:
        u = end - round((peak - x) * span / (peak - start))
        v = (
            low + round((high - low) * (y - base) / (shoulder - base))
            if y <= shoulder
            else high + round((y - shoulder) * span / (peak - start))
        )
        left.append(((u, v), flag))
    right.extend([((end + gap + round(7 * SCALE), bottom), 1), ((end + gap, top), 1)])


def split(path, arcs, tip, gap):
    """Remove only the section between the uprights. Retain both stems."""
    if len(arcs) == 2:
        down, up = arcs
        stop, back = up, down
    else:
        # Two serifs touch. Discard only the points of that contact.
        down, stop, up, back = arcs
    check(
        all(0 <= x < len(path) for x in arcs)
        and down != up
        and down != stop
        and up != back,
        "Missing crossbar",
    )
    left = sector(path, down, stop)
    right = sector(path, up, back)
    check(len(left) + len(right) <= len(path), "Overlapping grass arcs")
    ends(left, right, tip, gap)
    return left, right


def open_counter(outer, inner, up, down, tip, gap):
    """In 蒫 and 蘌 a lower stroke also joins the two uprights."""
    check(0 <= up < len(outer) and 0 <= down < len(inner), "Missing counter")
    left = [inner[down], outer[up - 1]]
    right = [outer[up], inner[down - 1]]
    ends(left, right, tip, gap)
    return sector(outer, up, up) + left[2:] + sector(inner, down, down) + right[2:]


def space(left, right, gap):
    """Make a narrow existing gap legible. Keep the outer ends untouched."""
    x = max(pt[0] for pt, _ in left)
    y = min(pt[0] for pt, _ in right)
    delta = gap - (y - x)
    check(0 < delta < 50 * SCALE, "Unnecessary or excessive change to the opening")

    # Scale only the inner extensions of the two bars, never the verticals.
    def limit(path, edge, sign, amount):
        xs = [
            u
            for i, ((u, v), flag) in enumerate(path)
            if flag & 1
            and u == path[i - 1][0][0]
            and abs(v - path[i - 1][0][1]) >= 23 * SCALE
        ]
        check(len(set(xs)) >= 2, "Missing stem")
        axis = max(xs, key=lambda z: z * sign)
        check((edge - axis) * sign > amount + 9 * SCALE, "Narrow arm")
        return [
            (
                (
                    v - round(amount * (v - axis) / (edge - axis)) * sign
                    if (v - axis) * sign > 0
                    else v,
                    z,
                ),
                f,
            )
            for (v, z), f in path
        ]

    return limit(left, x, 1, delta // 2), limit(right, y, -1, delta - delta // 2)


def change(g, mode, indices, tip, gap):
    check(15 <= gap <= 55, "Invalid grass spacing")
    gap = round(gap * SCALE)
    paths = list(contours(g))
    check(
        indices and min(indices) >= 0 and indices[0] < len(paths),
        "Invalid grass indices",
    )
    if mode == "separate":
        i, *arcs = indices
        paths[i : i + 1] = split(paths[i], arcs, tip, gap)
    elif mode == "stop":
        i, down, up = indices
        path = paths[i]
        check(
            0 <= down < len(path) and 0 <= up < len(path) and up != down,
            "Missing crossbar",
        )
        left = sector(path, down, up)
        right = sector(path, up, down)
        for arc in [left, right]:
            (x, y), a = arc[0]
            (u, v), b = arc[-1]
            check(
                a & b & 1
                and abs(x - u) < 12 * SCALE
                and 12 * SCALE < abs(y - v) < 47 * SCALE,
                "Not a pair of uprights",
            )
        check(right[0][0][0] - left[0][0][0] >= gap, "Narrow opening")
        paths[i : i + 1] = left, right
    elif mode == "space":
        check(
            len(indices) in (2, 4)
            and len(set(indices)) == len(indices)
            and max(indices) < len(paths),
            "Invalid pair of crosses",
        )
        for i, j in zip(indices[::2], indices[1::2], strict=True):
            paths[i], paths[j] = space(paths[i], paths[j], gap)
    elif mode == "counter":
        i, j, up, down = indices
        check(i != j and j < len(paths), "Invalid grass counter")
        paths[i] = open_counter(paths[i], paths[j], up, down, tip, gap)
        paths.pop(j)
    elif mode == "shorten":
        i, j = indices
        path = paths[i]
        for k in [j, j + 1]:
            (x, y), f = path[k]
            check(
                f & 1 and x + gap < min(path[j - 1][0][0], path[j + 2][0][0]),
                "Invalid grass arm",
            )
            path[k] = ((x + gap, y), f)
    else:
        raise ValueError(f"Unknown grass correction {mode}")
    result = set_contours(g, paths)
    verify_geometry(result)
    return result


def apply(plan, rows, noto):
    tip = terminal(noto)

    def transform(row, key, glyph):
        mode = row["action"]
        indices = list(map(int, row["indices"].split(",")))
        h = change(glyph, mode, indices, tip, int(row["gap"]))
        note = (
            "草冠の横画を両方の縦画で止める"
            if mode == "stop"
            else "草冠の左右を分ける、𨭬 JP cid61293"
            if mode in ("separate", "counter")
            else "草冠の左右の間隔を広げる"
        )
        return h, note

    return adjust(plan, rows, transform)


def adjust(plan, rows, transform):
    """Apply a sequence-keyed edit to the exact normalized drawing once."""
    seen = set()
    for row in rows:
        key = tuple(int(cp, 16) for cp in row["key"].split("+"))
        name = plan.keys[key]
        glyph = plan.glyphs[name]
        kind, source = plan.origins[name]
        check(
            name not in seen
            and glyph.numberOfContours > 0
            and fingerprint(glyph) == row["outline"],
            f"Unexpected drawing {key}",
        )
        h, note = transform(row, key, glyph)
        check(
            h.coordinates != glyph.coordinates
            and plan.horizontal[name][0] == EM
            and plan.vertical[name][0] == EM,
            f"Invalid correction {key}",
        )
        plan.glyphs[name] = h
        plan.horizontal[name] = (EM, h.xMin)
        plan.vertical[name] = (EM, ORIGIN - h.yMax)
        if kind.startswith("region-"):
            source = f"{chr(key[0])} {kind.removeprefix('region-')} {source}"
        if not kind.startswith("parts"):
            kind = "detail"
        plan.origins[name] = (kind, source + " / " + note)
        seen.add(name)
    return len(seen)
