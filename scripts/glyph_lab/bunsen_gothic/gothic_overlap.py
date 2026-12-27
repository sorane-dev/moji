"""Remove intersections in original IPAex outlines only when the ink is preserved."""

from __future__ import annotations

from copy import deepcopy
from itertools import product

import numpy as np

if __package__:
    from .gothic_fit import compile_face
    from .gothic_geometry import Outline
    from .gothic_quality import fit_error, render, soft_iou
else:
    from gothic_fit import compile_face
    from gothic_geometry import Outline
    from gothic_quality import fit_error, render, soft_iou


def separate_vertices(glyph):
    """Path union can leave two on-curve points at exactly the same intersection."""
    seen = {}
    for i, point in enumerate(glyph.coordinates):
        if not glyph.flags[i] & 1:
            continue
        if point in seen:
            for k, (dx, dy) in product(
                (i, seen[point]), ((1, 0), (-1, 0), (0, 1), (0, -1))
            ):
                other = deepcopy(glyph)
                other.coordinates[k] = (point[0] + dx, point[1] + dy)
                other.recalcBounds(None)
                if Outline(other).hits() == 0:
                    yield other
        else:
            seen[point] = i


def clean(font, plan):
    """Operate before inferring motion. Fail closed if an original shape would change."""
    if "gvar" in font:
        raise ValueError("Remove overlaps before rebuilding variable deltas")
    table = font["glyf"]
    work = {}
    for gid, name in enumerate(font.getGlyphOrder()):
        if gid in plan:
            continue
        g = table[name]
        if g.numberOfContours > 0 and Outline(g).hits():
            work[name] = deepcopy(g)
    if not work:
        return {}
    from fontTools.ttLib.removeOverlaps import removeOverlaps

    removeOverlaps(font, list(work), removeHinting=True, ignoreErrors=False)
    changed = {}
    for name, before in work.items():
        original = compile_face([before])
        advanced = font["hmtx"][name][0]
        h, tsb = font["vmtx"][name]
        result = table[name]
        best = None
        scores = {}
        candidates = (
            [result] if not Outline(result).hits() else separate_vertices(result)
        )
        for g in candidates:
            new = compile_face([g])
            vals = {}
            for px in (16, 32, 64, 256, 512):
                a, b = render(original, 1, px), render(new, 1, px)
                vals[px] = soft_iou(a, b)
                if px == 256 and (fit_error(a, b) or fit_error(b, a)):
                    break
            else:
                if (
                    min(vals.values()) >= 0.9987
                    and vals[256] >= 0.9998
                    and np.mean(list(vals.values()))
                    > (np.mean(list(scores.values())) if scores else 0)
                ):
                    scores, best = vals, g
        if best is None:
            raise ValueError(f"Unresolved IPAex contact {name}")
        table[name] = best
        font["hmtx"][name] = advanced, best.xMin
        font["vmtx"][name] = h, tsb + before.yMax - best.yMax
        changed[font.getGlyphID(name)] = scores
    return changed
