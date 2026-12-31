"""Reproduce the review set from the 0.008 GJ face, then screen 0.009."""

from __future__ import annotations

import argparse
from pathlib import Path

import freetype as ft

from bunsen_gothic.gothic_quality import render
from bunsen_gothic.proof_metrics import aligned, losses
from noto_parts import check

from .. import spacing
from ..contacts import audit
from ..harai.build import FILENAME
from ..plates import tsv
from ..spacing.screen import REFERENCE
from . import ANCHORS, FONT_SHA, VERSION, recipes
from .checks import COUNTERS


def candidates(admin, before, rows):
    """Include all ink warnings. Inspect counters sensitive to translation at 1,000 px."""
    raw = ft.Face(str(admin))
    old = ft.Face(str(before), index=1)
    selected = {}
    for row in rows:
        if not audit.flagged(row):
            continue
        if int(row["ink_lost"]):
            selected[row["id"]] = "ink"
            continue
        cp = int(row["key"].removeprefix("U+"), 16)
        a, b = (
            render(face, face.get_char_index(cp), REFERENCE, pad=REFERENCE // 4)
            for face in (raw, old)
        )
        if any(losses(a, b)[1:]) and not any(losses(a, aligned(a, b))[1:]):
            selected[row["id"]] = "counter"
    return selected


def report(admin, before, after, tables):
    old, new = (list(tsv(path)) for path in tables)
    edits = recipes()
    selected = candidates(admin, before, old)
    check(
        selected == {k: v["group"] for k, v in edits.items() if k not in ANCHORS},
        "Unexpected 0.008 selection",
    )
    previous, current = (
        {r["id"] for r in rows if audit.flagged(r)} for rows in (old, new)
    )
    check(
        not any(int(r["ink_lost"]) for r in new)
        and current == (previous - edits.keys()) | COUNTERS.keys(),
        "Unexpected remaining GJ warnings",
    )
    return {
        "candidates_before": selected,
        "cleared": sorted(previous - current),
        "added": sorted(current - previous),
        "counters_reference_and_proof": audit.counters(admin, after, edits, COUNTERS),
    }


def run(admin, previous, current, out):
    results, tables = audit.scan(
        admin,
        previous,
        current,
        out,
        (spacing.VERSION, spacing.FONT_SHA),
        (VERSION, FONT_SHA),
    )
    results.update(report(admin, previous / FILENAME, current / FILENAME, tables))
    audit.save(out, results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("admin", type=Path, help="Path to acgjm.ttf")
    parser.add_argument("previous", type=Path, help="Study Sans 0.008 directory")
    parser.add_argument("current", type=Path, help="Study Sans 0.009 directory")
    parser.add_argument("out", type=Path, help="New directory for screening results")
    run(**vars(parser.parse_args()))
