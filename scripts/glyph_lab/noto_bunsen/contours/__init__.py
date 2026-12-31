"""Study Sans 0.010. GJ stroke breaks and counters missed by the raster screen."""

from __future__ import annotations

from pathlib import Path

from noto_parts import check

from ..contacts import read_drawings

ROOT = Path(__file__).parent
VERSION = "0.010"
FONT_SHA = "6a058cbf4eecee6f8da03c3dbd2c0df2e214992f3170d2b42199065c3d9a20a4"
LEDGER_SHA = "40a64463e4bd2cad7b0496dd53419a424891f0060b34f30083e61ba93dcdc380"
CURVES_SHA = "41f1ba6e7155f166492af69abc8883af1dedab5be385561c3f6635c9b9f2ddea"
CROSSINGS = ("GJ001820", "GJ006451", "GJ006643", "GJ007850", "GJ006628", "GJ007843")


def recipes():
    edits = read_drawings(
        ROOT / "contours.tsv",
        ROOT / "contours.json",
        LEDGER_SHA,
        CURVES_SHA,
        total=19,
        priority=len(CROSSINGS),
    )
    check(
        tuple(edits)[: len(CROSSINGS)] == CROSSINGS
        and all(edits[k]["priority"] for k in CROSSINGS),
        "Unexpected review order",
    )
    return edits
