"""Replace the slanted top dot by the upright of Noto Serif CJK JP 庭.

Some figures have a freestanding dot, others already meet the horizontal.
Use the envelope of that same Noto dot and splice the replacement into the
upper edge of its bar. Row indices refer to normalized, unplaced Regular
outlines. Neither the template nor the placement comes from the proofs.
"""

from __future__ import annotations

from noto_parts import check, rings

from ..geometry import verify_geometry
from ..static import SCALE, assembled
from .crowns import adjust, contours, set_contours


def terminal(noto):
    cid = "cid16981"
    check(noto.getBestCmap()[ord("庭")] == cid, "Unexpected upright donor")
    right = rings(noto.getGlyphSet()[cid])[1]
    (path,) = contours(assembled([right]))
    tip = path[3:10]
    check(
        len(path) == 34
        and tip[0][0] == (2007, 2888)
        and tip[-1][0] == (2273, 2888)
        and tip[1][0] == (2007, 3432),
        "Changed upright of 庭",
    )
    return tip


def upright(tip, mark, base, weight, shift, drop):
    xs, ys = zip(*(p for p, _ in mark))
    width = max(xs) - min(xs)
    peak = max(ys) - round(drop * SCALE)
    height = peak - base
    check(
        50 * SCALE < width < 233 * SCALE
        and 48 * SCALE < height < 255 * SCALE
        and min(ys) >= base - 4 * SCALE,
        "Unexpected mark above bar",
    )
    check(
        45 <= weight <= 72 and abs(shift) <= 50 and 0 <= drop <= 48,
        "Invalid upright adjustment",
    )
    x0, y0 = tip[0][0]
    stem = tip[-1][0][0] - x0
    scale = weight * SCALE / stem
    left = round(
        (min(xs) + max(xs)) / 2 - width * 0.02 - weight * SCALE / 2 + shift * SCALE
    )
    # Keep the height chosen by Noto. Compress the serif only in the
    # shortest stacked forms where there is no room above the stem.
    cap_scale = min(scale, height / (94 * SCALE))
    points = []
    for (x, y), flag in tip:
        level = base if y == y0 else peak - round((tip[1][0][1] - y) * cap_scale)
        points.append(((left + round((x - x0) * scale), level), flag))
    return points


def change(glyph, edits, tip):
    paths = list(contours(glyph))
    removed = set()
    replaced = {}
    for bar, start, end, dot, weight, shift, drop in edits:
        check(
            0 <= bar < len(paths) and -1 <= dot < len(paths) and dot != bar,
            "Missing top mark or bar",
        )
        path = paths[bar]
        check(
            0 <= start < len(path) and 0 <= end < len(path) and start != end,
            "Unexpected top edge",
        )
        (x0, y0), f0 = path[start]
        (x1, y1), f1 = path[end]
        check(f0 & f1 & 1 and y0 == y1 and x0 < x1, "Expected a level top edge")
        n = (end - start - 1) % len(path)
        if dot < 0:
            check(5 <= n <= 39, "Expected an attached dot")
            mark = (path + path)[start + 1 : start + 1 + n]
        else:
            check(n == 0 and dot not in removed, "Expected a separate dot")
            mark = paths[dot]
            removed.add(dot)
        points = upright(tip, mark, y0, weight, shift, drop)
        check(
            x0 < points[0][0][0] and points[-1][0][0] < x1,
            "Upright would extend beyond top edge",
        )
        replaced.setdefault(bar, []).append((start, end, points))
    check(not removed.intersection(replaced), "Overlapping top marks")
    # Two posts on the same contour (e.g. the two 辛) are both indexed
    # in the original path. Rotate it once before splicing either one.
    for bar, cuts in replaced.items():
        path = paths[bar]
        origin = cuts[0][0]
        path = path[origin:] + path[:origin]
        shifted = sorted(
            ((a - origin) % len(path), (b - origin) % len(path), v) for a, b, v in cuts
        )
        stop = len(path)
        for a, b, v in reversed(shifted):
            check(a < b <= stop, "Overlapping bar edits")
            path[a + 1 : b] = v
            stop = a
        paths[bar] = path
    result = set_contours(glyph, [p for k, p in enumerate(paths) if k not in removed])
    verify_geometry(result)
    return result


def apply(plan, rows, noto):
    tip = terminal(noto)

    def transform(row, key, glyph):
        edits = [tuple(map(int, edit.split(","))) for edit in row["edits"].split()]
        check(1 <= len(edits) <= 4, "Unexpected number of uprights")
        return change(glyph, edits, tip), "横画の上の点を縦画に変更、庭 JP cid16981"

    return adjust(plan, rows, transform)
