"""Keep small form differences visible after whole-part matching.

Recognize a dot/vertical discrepancy in the top line. Only the vertical
of 庭 is available as a correction. A position on the GJ proof does not
supply control points, a target outline or measurements for the new stem.
"""

from __future__ import annotations

from copy import deepcopy
from statistics import median

from noto_parts import check

from .. import figure_posts, geometry
from ..mincho import posts
from ..static import SCALE
from . import deconstructor as dc
from .gj_parts import render, tile_cost

PROBES = tuple(f"cap-{x}-{y}-vertical" for x in range(24, 145, 8) for y in (24, 32))
WEIGHT = 58


def changes(before, after):
    for key in PROBES:
        goal = figure_posts.observe(before, key)
        if goal:
            current = figure_posts.observe(after, key)
            if current and current != goal:
                yield key, goal, current


def observe(ink, signals, expected):
    return all(figure_posts.observe(ink, key) == expected for key, _, _ in signals)


def positions(glyph, column):
    """CFF-to-quadratic path indices of an attached or freestanding top dot."""
    paths = list(dc.contours(glyph))
    target = (column - 4) / 160 * 1000
    for j, p in enumerate(paths):
        n = len(p)
        for start, ((x0, y), flag) in enumerate(p):
            if not flag & 1 or not 602 * SCALE <= y <= 787 * SCALE:
                continue
            for length in (1, *range(6, min(41, n))):
                end = (start + length) % n
                (x1, y1), flag1 = p[end]
                if y1 != y or not flag1 & 1 or x1 - x0 < 215 * SCALE:
                    continue
                if length == 1:
                    marks = [(i, path) for i, path in enumerate(paths) if i != j]
                else:
                    marks = [(-1, (p + p)[start + 1 : start + length])]
                for dot, path in marks:
                    a, b, c, d = dc.bounds(path)
                    if (
                        b < y - 4 * SCALE
                        or d < 792 * SCALE
                        or d - y < 48 * SCALE
                        or c - a > 205 * SCALE
                        or not x0 < a < c < x1
                        or abs((a + c) / (2 * SCALE) - target) > 80
                    ):
                        continue
                    yield j, start, end, dot, WEIGHT, 0, 0


def splice(glyph, edit, tip):
    """Verify that points outside the chosen mark survived verbatim."""
    bar, start, end, dot, *_ = edit
    old = list(dc.contours(glyph))
    result = posts.change(deepcopy(glyph), [tuple(edit)], tip)
    new = list(dc.contours(result))
    i = bar - int(0 <= dot < bar)
    path = old[bar]
    before = path[start:] + path[:start]
    keep = (end - start) % len(path)
    check(
        new[i][1 + len(tip) :] == before[keep:] and new[i][0] == before[0],
        "Altered shared path outside dot",
    )
    other = [p for j, p in enumerate(old) if j not in (dot, bar)]
    check(other == new[:i] + new[i + 1 :], "Unexpected edit outside dot")
    result.recalcBounds(None)
    geometry.verify_geometry(result)
    return result


def propose(glyph, tip, reference):
    proof = render([glyph])[0]
    signals = list(changes(reference, proof))
    if not signals:
        return None
    if len(signals) < 2 or not all(
        expected == "vertical" for _, expected, _ in signals
    ):
        return None
    xs = [int(key.split("-")[1]) for key, _, _ in signals]
    options = list(positions(glyph, median(xs)))
    if len(options) != 1:
        return None
    edit = options[0]
    try:
        revised = splice(glyph, edit, tip)
    except ValueError:
        return None
    mask = render([revised])[0]
    if (
        not observe(mask, signals, "vertical")
        or any(changes(reference, mask))
        or tile_cost(mask, reference) >= tile_cost(proof, reference)
    ):
        return None
    return revised, edit, signals


# Search seats and edits for dot/vertical differences under 山 or 艹.
# The full, unplaced proof is independently read before and after splicing.
INNER = {
    "GJ007296": (104, 48, (4, 10, 23, -1, 58, 0, 0)),
    "GJ002768": (80, 64, (1, 9, 23, -1, 58, 0, 0)),
    "GJ007177": (80, 48, (2, 104, 118, -1, 58, 0, 0)),
    "GJ006967": (104, 80, (6, 10, 26, -1, 58, -12, 13)),
    "GJ006786": (80, 64, (1, 10, 26, -1, 58, 0, 0)),
}


def repair(name, glyph, tip, reference):
    if name not in INNER:
        return propose(glyph, tip, reference)
    x, y, edit = INNER[name]
    signals = [(f"cap-{x}-{y}-vertical", "vertical", "dot")]
    check(
        observe(reference, signals, "vertical")
        and observe(render([glyph])[0], signals, "dot"),
        "Unexpected interior dot " + name,
    )
    revised = splice(glyph, edit, tip)
    check(observe(render([revised])[0], signals, "vertical"), "Lost vertical " + name)
    return revised, edit, signals
