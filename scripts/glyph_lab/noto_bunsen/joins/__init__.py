"""Reproducible GJ corrections on the 0.005 Regular proof."""

from __future__ import annotations

import json
from bisect import bisect_left
from pathlib import Path

from bunsen_gothic.static_proof import outline
from noto_parts import check, sha

from ..harai.curves import encode, points
from ..plates import tsv
from ..static import SCALE

VERSION = "0.006"
ROOT = Path(__file__).parent
LEDGER_SHA = "af60812930790decae13f5ff6751a10043de6dc522ee54ae932e6c1bedc16796"
CURVES_SHA = "7f59c0f2c2560e785691c4cb176fa2f5f0d1c2e57734fcb009007d0bbc23c7d8"


def recipes():
    """The allowlist is specific to the pinned font. Never infer a GJ ID from a GID."""
    table = ROOT / "joins.tsv"
    file = ROOT / "redrawn.json"
    check(sha(file) == CURVES_SHA and sha(table) == LEDGER_SHA, "Unreviewed GJ edits")
    curves = json.loads(file.read_text(encoding="utf8"))
    results = {}
    for r in tsv(table):
        label = r["id"]
        marks = [list(map(int, xy.split(","))) for xy in r["marks"].split()]
        ends = list(map(int, r["ends"].split()))
        drawing = curves.pop(label, None)
        check(
            label not in results
            and r["key"].startswith("U+")
            and bool(ends) != bool(drawing)
            and bool(drawing) == bool(r["note"])
            and marks
            and all(len(p) == 2 and min(p) >= 0 and max(p) <= 1000 for p in marks)
            and (drawing or len(ends) == len(marks)),
            f"Invalid correction {label}",
        )
        results[label] = {
            "cp": int(r["key"].removeprefix("U+"), 16),
            "ends": ends,
            "marks": marks,
            "drawing": drawing,
            "note": r["note"] or f"突き出し{len(ends)}か所",
        }
    check(not curves and len(results) == 170, "Unexpected GJ correction set")
    return results


def trim(glyph, ends):
    """Remove a small rectangular step between two collinear straight runs.

    The ledger names D in the contour sequence A-B-C-D-E-F. Keep A and F,
    dropping B-C-D-E. Work on the original point indices, including across
    the start/end of a contour. Never trim the end of an arbitrary stem.
    """
    removed = set()
    for j in ends:
        check(0 <= j < len(glyph.flags), "Bad vertex")
        ring = bisect_left(glyph.endPtsOfContours, j)
        start = glyph.endPtsOfContours[ring - 1] + 1 if ring else 0
        length = glyph.endPtsOfContours[ring] + 1 - start
        ids = [start + (j - start + k) % length for k in range(-3, 3)]
        check(
            length >= 7 and all(glyph.flags[p] & 1 for p in ids),
            "Cannot straighten a curve",
        )
        a, b, c, d, e, f = (complex(*glyph.coordinates[p]) for p in ids)
        # Rotate into the local writing direction. The small height is on
        # the outside of the bar. Allow one unit of rounding on its edge.
        v = d - c
        check(110 <= abs(v) <= 433, "Unexpected cap width")
        u = complex(round(v.real / abs(v)), round(v.imag / abs(v)))
        heights = [(p / u).imag for p in (a, b, e, f)]
        arms = [(p / u) for p in (c - b, d - e)]
        check(
            abs(u) == 1
            and max(heights) - min(heights) <= 1
            and min(((b - a) / u).real, ((f - e) / u).real) >= round(24 * SCALE)
            and all(0 < p.imag < 24 * SCALE and abs(p.real) <= 15 for p in arms)
            and not removed.intersection(ids[1:5]),
            "Not an isolated short step",
        )
        removed.update(ids[1:5])

    parts = []
    start = 0
    for r, end in enumerate(glyph.endPtsOfContours):
        path = points(glyph, r)
        remaining = [pt for i, pt in enumerate(path, start) if i not in removed]
        check(len(remaining) >= 3, "Trim removed a contour")
        parts.append(r if len(path) == len(remaining) else encode(remaining))
        start = end + 1
    return outline(glyph, parts)
