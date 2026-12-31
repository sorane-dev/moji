"""Repeat the GJ raster and outline screens on Study Sans 0.009 and 0.010."""

from __future__ import annotations

import argparse
from pathlib import Path

from noto_parts import check

from .. import strokes
from ..contacts import audit
from ..harai.build import FILENAME
from ..plates import tsv
from . import FONT_SHA, VERSION, outlines, recipes


def report(admin, before, after, tables):
    old, new = (list(tsv(path)) for path in tables)
    raster, repeated = (
        {r["id"] for r in rows if audit.flagged(r)} for rows in (old, new)
    )
    check(raster == repeated, "Changed 256 px warning set")
    entries = ((r["id"], int(r["key"].removeprefix("U+"), 16)) for r in old)
    previous, current = outlines.screen(admin, before, after, entries)
    # Selection comes from the two input screens, independently of the ledger.
    candidates = previous.keys() - raster
    check(candidates == recipes().keys(), "Unexpected outline candidates")
    check(
        current == {k: v for k, v in previous.items() if k in raster},
        "Changed or unresolved outline warnings",
    )
    return {
        "outlines_before": previous,
        "outlines_after": current,
        "missed_by_raster_before": sorted(candidates),
        "missed_by_raster_after": sorted(current.keys() - repeated),
        "union_before": sorted(previous.keys() | raster),
        "union_after": sorted(current.keys() | repeated),
    }


def run(admin, previous, current, out):
    results, tables = audit.scan(
        admin,
        previous,
        current,
        out,
        (strokes.VERSION, strokes.FONT_SHA),
        (VERSION, FONT_SHA),
    )
    results.update(report(admin, previous / FILENAME, current / FILENAME, tables))
    audit.save(out, results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("admin", type=Path, help="Path to acgjm.ttf")
    parser.add_argument("previous", type=Path, help="Study Sans 0.009 directory")
    parser.add_argument("current", type=Path, help="Study Sans 0.010 directory")
    parser.add_argument("out", type=Path, help="New directory for screening results")
    run(**vars(parser.parse_args()))
