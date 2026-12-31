"""Reproduce the 55 crowded GJ drawings selected from Study Sans 0.007."""

from __future__ import annotations

import argparse
from pathlib import Path

import freetype as ft

from bunsen_gothic.gothic_quality import render
from bunsen_gothic.proof_metrics import confirmed_joins
from noto_parts import check

from .. import contacts
from ..contacts import audit
from ..contacts.checks import CONTACT_PHASES, CONTACT_SIZES, offset
from ..gj_check import counts
from ..harai.build import FILENAME
from ..plates import tsv
from . import FONT_SHA, VERSION, recipes
from .checks import COUNTERS


def score(ink_delta, counter_delta):
    """A merger reduces ink regions. A closed gap adds an enclosed white region."""
    return counter_delta - ink_delta


def candidates(admin, proof, rows):
    raw = ft.Face(str(admin))
    trial = ft.Face(str(proof), index=1)
    selected = {}
    for row in rows:
        if row["sample"] != "other":
            continue
        # The 256 px origin in this table is one of the twelve required samples.
        if score(int(row["ink_delta"]), int(row["counter_delta"])) < 5:
            continue
        cp = int(row["key"].removeprefix("U+"), 16)
        values, pairs = [], []
        for phase in CONTACT_PHASES:
            offset((raw, trial), phase)
            for size in CONTACT_SIZES:
                a, b = (
                    render(face, face.get_char_index(cp), size, pad=size // 4)
                    for face in (raw, trial)
                )
                black, white = counts(a)
                ink, enclosed = counts(b)
                values.append(score(ink - black, enclosed - white))
                pairs.append(confirmed_joins(a, b))
        if min(values) >= 5:
            selected[row["id"]] = {
                "min_score": min(values),
                "min_pairs": min(pairs),
                "pairs_256": pairs[0],
                "warning_256": audit.flagged(row),
            }
    return selected


def report(admin, before, after, tables):
    old, new = (list(tsv(path)) for path in tables)
    selected = candidates(admin, before, old)
    remaining = candidates(admin, after, new)
    edits = recipes()
    check(
        set(selected) == edits.keys() - contacts.recipes().keys()
        and all(row["min_pairs"] > 0 for row in selected.values()),
        "Unexpected initial selection",
    )
    priority = sorted(k for k, row in selected.items() if row["min_score"] >= 6)
    check(
        priority == sorted(k for k, v in edits.items() if v["priority"]),
        "Priority set changed",
    )
    check(not remaining, "Persistent crowding remains in 0.008")
    warnings = [{r["id"] for r in rows if audit.flagged(r)} for rows in (old, new)]
    return {
        "candidates_before": selected,
        "candidates_after": remaining,
        "priority": priority,
        "cleared": sorted(warnings[0] - warnings[1]),
        "added": sorted(warnings[1] - warnings[0]),
    }


def run(admin, previous, current, out):
    results, tables = audit.scan(
        admin,
        previous,
        current,
        out,
        (contacts.VERSION, contacts.FONT_SHA),
        (VERSION, FONT_SHA),
    )
    before, after = previous / FILENAME, current / FILENAME
    results.update(report(admin, before, after, tables))
    results["counters_reference_and_proof"] = audit.counters(
        admin, after, contacts.recipes() | recipes(), COUNTERS
    )
    audit.save(out, results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("admin", type=Path, help="Path to acgjm.ttf")
    parser.add_argument("previous", type=Path, help="Study Sans 0.007 directory")
    parser.add_argument("current", type=Path, help="Study Sans 0.008 directory")
    parser.add_argument("out", type=Path, help="New directory for screening results")
    run(**vars(parser.parse_args()))
