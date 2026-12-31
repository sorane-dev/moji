"""Study Sans 0.009. Horizontal strokes, dots and counters in 33 GJ glyphs."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from noto_parts import check

from ..contacts import read_drawings

ROOT = Path(__file__).parent
VERSION = "0.009"
FONT_SHA = "14f9ba11085d8c2917c2d4d691873fdba985e99a1d584fc3425dd14e9b796007"
LEDGER_SHA = "3309f42365c238245e07dc4f0c69648d9b0c3158dd9be5ab986f7a5965842c45"
CURVES_SHA = "721b78acfa0e0d55880161367bef5ae76214dbf672f087cd7e633352c7a6948b"
ANCHORS = ("GJ000255", "GJ000407")


def recipes():
    edits = read_drawings(
        ROOT / "strokes.tsv",
        ROOT / "strokes.json",
        LEDGER_SHA,
        CURVES_SHA,
        total=33,
        priority=len(ANCHORS),
    )
    check(
        tuple(edits)[:2] == ANCHORS
        and all(
            row["priority"] == (row["group"] == "anchors") == (label in ANCHORS)
            for label, row in edits.items()
        )
        and Counter(row["group"] for row in edits.values())
        == {"anchors": 2, "ink": 18, "counter": 13},
        "Unexpected stroke review groups",
    )
    return edits
