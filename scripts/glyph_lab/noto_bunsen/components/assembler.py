"""Compose an MJ proof from a structure and a library of OFL vectors.

The policy here is conservative: restore, change a detached top mark, or
replace a whole isolated left side. Do not guess which curves to cut when
sides touch. A truth table is never an outline or a placement target.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from noto_parts import check

from .. import geometry
from ..mincho import posts
from ..mincho.crowns import contours
from ..mincho.quickproof.run import impression
from ..static import SCALE
from . import deconstructor as dc
from . import recognizer
from .model import Structure


def single(items, role):
    check(len(items) == 1, "No unique " + role)
    return items[0]


def cap_plan(glyph, tip):
    """Resolve the layout of the dot, horizontal, and lower upright afresh.

    These measurements are local to Noto Serif 400, in the 4096-em proof.
    The stem width is measured across the straight sides, not the serif.
    """
    paths = list(contours(glyph))
    dots = []
    bars = []
    feet = []
    stems = []
    for j, path in enumerate(paths):
        a, b, c, d = dc.bounds(path)
        if a < 1000 and 370 < c - a < 800 and 380 < d - b < 820 and b > 2490:
            dots.append(j)
        for n, ((x, y), flag) in enumerate(path):
            next_point = (n + 1) % len(path)
            (u, v), other = path[next_point]
            if not flag & other & 1:
                continue
            if y == v and x < 725 and 555 < u - x < 1320 and 2320 <= y <= 2820:
                bars.append((j, n, next_point, y, u))
            if u == x and x < 1320 and y < 110 and v - y > 720:
                feet.append((j, x))
            if u == x and v < 110 and y - v > 720:
                stems.append((j, x))
    di = single(dots, "detached dot")
    j, first, last, base, end = single(bars, "horizontal")
    index, left = single(feet, "lower upright")
    check(index == j, "Disconnected stem")
    weight = (
        single(
            [
                round((x - left) / SCALE)
                for k, x in stems
                if k == j and 54 <= round((x - left) / SCALE) <= 65
            ],
            "stem width",
        )
        - 2
    )
    initial = posts.upright(tip, paths[di], base, weight, 0, 0)
    # Centre on the foot with a small optical inset. Leave room at the end
    # of the bar for the following diagonal stroke.
    target = min(left - round(SCALE * 5), end - round(SCALE * (weight + 28)))
    shift = round((target - initial[0][0][0]) / SCALE)
    return j, first, last, di, weight, shift, 0


def starts_at_upright(path):
    """A previous edit on a shared contour already chose its start point."""
    if len(path) < 9:
        return False
    (x, y), (a, b), (c, d) = [p for p, _ in path[:3]]
    return x < a and y == b and a == c and d - b > 240 and path[7][0][1] == y


def lift(glyph, tip):
    edit = cap_plan(glyph, tip)
    bar, start, _, dot, *_ = edit
    old = list(contours(glyph))
    corrected = posts.change(glyph, [edit], tip)
    new = list(contours(corrected))
    remaining = [path for i, path in enumerate(old) if i != dot]
    j = bar - int(dot < bar)
    # Verify the *whole* shared path, including points that might also belong
    # to the right. The only range permitted to be new is the inserted tip.
    original = old[bar][start:] + old[bar][:start]
    check(
        new[j][:1] + new[j][1 + len(tip) :] == original,
        "Another stroke on the same contour changed",
    )
    cap = new[j][1 : 1 + len(tip)]
    a, bottom, b, top = dc.bounds(cap)
    check(
        0 < a < b < 1600
        and bottom == original[0][0][1]
        and top == dc.bounds(old[dot])[3],
        "The tip leaves the expected area",
    )
    if starts_at_upright(old[bar]):
        # Commuting two edits must not rotate a previously recorded contour.
        i = new[j].index(old[bar][0])
        new[j] = new[j][i:] + new[j][:i]
        corrected = dc.glyph(new)
    check(
        len(remaining) == len(new)
        and all(new[i] == p for i, p in enumerate(remaining) if i != j),
        "An unrelated contour changed",
    )
    return corrected, edit


def gap(left, right):
    """Distance between the two masks in 512 ppem pixels; zero means touch."""
    face = geometry.tiny_face([dc.glyph(left), dc.glyph(right)])
    a, b = [impression(face, i, 512) >= 96 for i in (1, 2)]
    check(a.any() and b.any(), "Empty compound")
    space = cv2.distanceTransform((~a).astype(np.uint8), cv2.DIST_C, 3)
    return int(space[b].min())


def matching(g, shape):
    trial = geometry.tiny_face([g])
    observed = recognizer.read(impression(trial, 1))
    check(observed is not None and observed.shape == shape, "Unconfirmed assembly")


def replacements(layout, body, library, target):
    """Rank same-weight complete left parts by original envelope.

    No warp and no offset search: among parts that fit, minimize the sum of
    the absolute differences at the four edges. The final tie is the local
    name within the pinned donor library, not an ID in the other font.
    """
    check(layout.split, "Cannot exchange a joined side")
    left, right = (p.placed(body.vectors) for p in layout.pieces)
    box = dc.envelope(left)
    available = []
    for label, candidate in library.layouts.items():
        if (
            not candidate.split
            or candidate.shape != target
            or not library.entries[label]["cid"]
        ):
            continue
        arm = candidate.pieces[0].placed(library.vectors)
        delta = [abs(a - b) for a, b in zip(box, dc.envelope(arm), strict=True)]
        if max(delta) <= round(60 * SCALE):
            available.append((sum(delta), label, arm))
    for order, (cost, label, arm) in enumerate(sorted(available), 1):
        result = dc.glyph(arm + right)
        try:
            geometry.verify_geometry(result)
            clearance = gap(arm, right)
            if clearance < 3:
                continue
            matching(result, target)
        except ValueError:
            continue
        check(
            list(contours(result))[len(arm) :] == right,
            "An unrelated component changed",
        )
        yield (
            result,
            {
                "donor": label,
                "rank": order,
                "candidates": len(available),
                "score": cost,
                "gap_512": clearance,
                "right": layout.pieces[1].key,
            },
        )


def exchange(layout, body, library, target):
    first = next(replacements(layout, body, library, target), None)
    if first is None:
        raise ValueError("No separated donor fits")
    return first


@dataclass
class Result:
    glyph: object
    requested: Structure
    action: str
    detail: dict


def compose(label, body, library, target):
    layout = body.layouts[label]
    source = body.glyph(label)
    before = layout.shape
    if target == before:
        return Result(source, target, "restore", {})
    try:
        if (
            target.left == before.left
            and before.head == "dot"
            and target.head == "vertical"
        ):
            # A detached dot can be edited even when the two sides are joined.
            check(layout.pieces[0].role in ("head", "left"), "No separate mark")
            g, plan = lift(source, library.meta["upright"]["outline"])
            matching(g, target)
            action = "upright"
            detail = {"source": library.meta["upright"]["source"], "edit": plan}
        else:
            g, detail = exchange(layout, body, library, target)
            action = "exchange"
        check(g.compile(None) != source.compile(None), "No outline change")
        return Result(g, target, action, detail)
    except ValueError as e:
        return Result(source, target, "hold", {"reason": str(e)})
