"""Compare distinct glyphs of one Unicode base at the default and four other weights."""

from __future__ import annotations

import itertools
from collections import defaultdict

import freetype as ft

if __package__:
    from .gothic_quality import render, soft_iou
    from .gothic_sweep import SIZES, faces
else:
    from gothic_quality import render, soft_iou
    from gothic_sweep import SIZES, faces


def grouped(font):
    """Include the default glyph. Omit selectors that are aliases of the same GID."""
    cmap = font.getBestCmap()
    groups = defaultdict(set)
    for table in font["cmap"].tables:
        if table.format != 14:
            continue
        for rows in table.uvsDict.values():
            for cp, name in rows:
                if cp in cmap:
                    groups[cp].add(font.getGlyphID(cmap[cp]))
                if name:
                    groups[cp].add(font.getGlyphID(name))
                elif cp not in cmap:
                    raise ValueError("Default variation without a base glyph")
    return {cp: sorted(ids) for cp, ids in groups.items() if len(ids) > 1}


def gap(a, b):
    return 1.0 - soft_iou(a, b)


def problem(source, base, trial):
    """Flag only pairs that were distinct in both independent references."""
    lower = min(source, base)
    if lower > 0 and trial == 0:
        return "identical"
    if lower >= 0.005 and trial < lower * 0.1:
        return "collapsed"
    return None


def compare(groups, source, before, after):
    if not groups or set(before) != set(SIZES) or set(after) != set(SIZES):
        raise ValueError("Missing IVS pairs or masters")
    totals = {w: {"identical": 0, "near": 0} for w in SIZES}
    count = 0
    pairs = set()
    warnings = []
    inherited = []
    for cp, ids in sorted(groups.items()):
        if ids != sorted(set(ids)) or len(ids) < 2 or min(ids) < 1:
            raise ValueError("Expected distinct non-default GIDs")
        originals = {i: render(source, i, pad=32) for i in ids}
        hints = {
            (i, j): gap(originals[i], originals[j])
            for i, j in itertools.combinations(ids, 2)
        }
        pairs.update(hints)
        count += len(hints)
        for (i, j), v in hints.items():
            if v == 0:
                inherited.append([cp, i, j])
        for w in SIZES:
            old = {i: render(before[w], i, pad=32) for i in ids}
            new = {i: render(after[w], i, pad=32) for i in ids}
            for (i, j), orig in hints.items():
                a = gap(old[i], old[j])
                b = gap(new[i], new[j])
                totals[w]["identical"] += int(b == 0)
                totals[w]["near"] += int(b < 0.005)
                reason = problem(orig, a, b)
                if reason:
                    warnings.append(
                        {
                            "cp": cp,
                            "gids": [i, j],
                            "weight": w,
                            "reason": reason,
                            "source": orig,
                            "base": a,
                            "trial": b,
                        }
                    )
    return {
        "bases": len(groups),
        "pairs": count,
        "distinct_pairs": len(pairs),
        "weights": totals,
        "source_identical": inherited,
        "issues": warnings,
    }


def check(mj, base, candidate, src, old, new):
    groups = grouped(mj)
    if groups != grouped(base) or groups != grouped(candidate):
        raise ValueError("Variation group membership changed")
    return compare(groups, ft.Face(str(src)), faces(str(old), 0), faces(str(new), 0))
