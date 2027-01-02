"""Short left-falling strokes at the head of 隹 in Regular.

Fit the upper stroke from 集 or 隹 to a horizontal on an existing
Noto drawing. Both the contour indices and offsets in the table
refer to the unplaced outline and are specific to the 400 master.
"""

from __future__ import annotations

from noto_parts import check, rings

from ..geometry import verify_geometry
from ..static import assembled
from .crowns import adjust, contours, set_contours


def templates(noto):
    sources = {}
    for letter, cid in (("集", "cid43201"), ("隹", "cid43176")):
        check(noto.getBestCmap()[ord(letter)] == cid, "Unexpected 隹 donor")
        outline = assembled([rings(noto.getGlyphSet()[cid])[1]])
        (path,) = contours(outline)
        if letter == "集":
            stroke = path[8:20]
            expected = (1950, 2884)
        else:
            stroke = path[77:] + path[:9]
            expected = (2036, 2544)
        check(
            stroke[0][0] == expected
            and stroke[-1][0][1] == expected[1]
            and stroke[-1][0][0] > expected[0]
            and stroke[0][1] & stroke[-1][1] & 1,
            "Changed short stroke",
        )
        sources[letter] = stroke
    return sources


def fit(stroke, x, y, width, height):
    left, base = stroke[0][0]
    w = max(p[0] - left for p, f in stroke)
    h = max(p[1] - base for p, f in stroke)
    check(194 <= width <= 778 and 112 <= height <= 1100, "Invalid short stroke")
    return [
        ((x + round((a - left) * width / w), y + round((b - base) * height / h)), flag)
        for (a, b), flag in stroke
    ]


def change(glyph, edits, strokes):
    paths = list(contours(glyph))
    removed = set()
    cuts = {}
    for k, u, v, dot, dx, width, height, large in edits:
        check(
            0 <= k < len(paths)
            and -1 <= dot < len(paths)
            and k != dot
            and large in (0, 1),
            "Invalid short stroke index",
        )
        p = paths[k]
        check(0 <= u < len(p) and 0 <= v < len(p), "Missing edge below 隹 stroke")
        (x, y), a = p[u]
        (r, t), b = p[v]
        check(
            y == t and x < r and a & b & 1 and 0 < dx < r - x,
            "Expected level bar below 隹",
        )
        span = (v - u - 1) % len(p)
        if dot < 0:
            check(5 <= span <= 32, "Missing dot on edge")
        else:
            check(
                span == 0 and dot not in removed and len(paths[dot]) <= 31,
                "Missing separate dot",
            )
            removed.add(dot)
        stroke = fit(strokes["隹" if large else "集"], x + dx, y, width, height)
        check(stroke[-1][0][0] < r, "Short stroke collides with terminal")
        cuts.setdefault(k, []).append((u, v, stroke))
    check(not removed.intersection(cuts), "Conflicting short stroke edits")
    for k, spans in cuts.items():
        p = paths[k]
        origin = spans[0][0]
        length = len(p)
        p = p[origin:] + p[:origin]
        last = length
        for u, v, stroke in sorted(
            (
                ((a - origin) % length, (b - origin) % length, shape)
                for a, b, shape in spans
            ),
            reverse=True,
        ):
            check(u < v <= last, "Overlapping edits to 隹")
            p[u + 1 : v] = stroke
            last = u
        paths[k] = p
    result = set_contours(glyph, [p for n, p in enumerate(paths) if n not in removed])
    verify_geometry(result)
    return result


def apply(plan, rows, noto):
    strokes = templates(noto)

    def transform(row, key, glyph):
        edits = [tuple(map(int, v.split(","))) for v in row["edits"].split()]
        check(1 <= len(edits) <= 4, "Unexpected number of short strokes")
        donors = "、".join(
            [
                "隹 JP cid43176" if large else "集 JP cid43201"
                for large in sorted({v[-1] for v in edits})
            ]
        )
        return change(glyph, edits, strokes), "隹の短い画を左払いに変更、" + donors

    return adjust(plan, rows, transform)
