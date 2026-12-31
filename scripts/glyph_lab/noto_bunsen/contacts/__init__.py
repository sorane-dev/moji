"""Reviewed GJ redraws for the Study Sans Regular proof."""

from __future__ import annotations

import json
from pathlib import Path

from noto_parts import check, sha

from ..plates import tsv

VERSION = "0.007"
ROOT = Path(__file__).parent
FONT_SHA = "a476bd0f7265a8431eed9769a27419e96df1ceceb1d28188c36d78c906274249"
LEDGER_SHA = "2c5c796433028e211ffcb3f619ac4b78acabd1af1c1bf117eb471a6ba28b0734"
CURVES_SHA = "87a84bb6cc6248c99b7fc3e914c20670877a32288f54caceb8c884dc65eec03e"


def read_drawings(table, file, ledger_sha, curves_sha, *, total, priority):
    """Read a reviewed set of strokes and its inspection coordinates."""
    check(sha(table) == ledger_sha and sha(file) == curves_sha, "Unreviewed drawings")
    curves = json.loads(file.read_text(encoding="utf8"))
    edits = {}
    for row in tsv(table):
        label = row["id"]
        marks = [list(map(int, p.split(","))) for p in row["marks"].split()]
        probes = []
        for pos in row["probes"].split():
            start, runs = pos.split("=")
            probes.append((start[0], int(start[1:]), int(runs)))
        drawing = curves.pop(label)
        check(
            label not in edits
            and row["key"].startswith("U+")
            and int(row["ink"]) > 0
            and int(row["counters"]) >= 0
            and drawing
            and all(isinstance(s, str) and s for s in drawing)
            and marks
            and all(len(p) == 2 and 0 <= min(p) <= max(p) <= 1000 for p in marks)
            and row["note"]
            and row["priority"] in ("0", "1")
            and len(set(probes)) == len(probes) == 3
            and any(axis == "x" for axis, _, _ in probes)
            and all(
                axis in ("x", "y") and 0 < p < 980 and n > 0 for axis, p, n in probes
            ),
            f"Invalid drawing or review metadata for {label}",
        )
        edits[label] = {
            "cp": int(row["key"].removeprefix("U+"), 16),
            "drawing": drawing,
            "priority": row["priority"] == "1",
            "regions": (int(row["ink"]), int(row["counters"])),
            "probes": probes,
            "marks": marks,
            "note": row["note"],
        }
        if "group" in row:
            edits[label]["group"] = row["group"]
    check(
        not curves
        and len({row["cp"] for row in edits.values()}) == len(edits) == total,
        "Unexpected drawing set",
    )
    check(
        sum(row["priority"] for row in edits.values()) == priority, "Wrong priority set"
    )
    return edits


def recipes():
    return read_drawings(
        ROOT / "contacts.tsv",
        ROOT / "drawings.json",
        LEDGER_SHA,
        CURVES_SHA,
        total=61,
        priority=39,
    )
