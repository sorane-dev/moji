"""Reproduce the 0.006 screening and repeat it on the saved 0.007 GJ face."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import freetype as ft

from bunsen_gothic.gothic_quality import render
from bunsen_gothic.proof_metrics import confirmed_joins
from noto_parts import check, sha

from ..gj_check import compare_face, counts
from ..harai.build import FILENAME, components
from ..joins import VERSION as BASE_VERSION
from ..joins.build import FONT_SHA as BASE_SHA
from ..plates import tsv
from ..supplements import ADMIN, DIGESTS
from . import FONT_SHA, VERSION, recipes
from .checks import CONTACT_PHASES, CONTACT_SIZES, COUNTERS, offset


def large_change(ink_delta, counter_delta):
    """Screen for merged black areas or newly enclosed spaces, at 256 px."""
    return ink_delta <= -5 or counter_delta >= 4


def candidates(rows):
    return {
        row["id"]: row
        for row in rows
        if row["sample"] == "other"
        and large_change(int(row["ink_delta"]), int(row["counter_delta"]))
    }


def flagged(row):
    return any(int(row[k]) for k in ("ink_lost", "counter_lost", "counter_merged"))


def priority(raw, old, row):
    """Require persistent changes even when one-pixel islands are counted."""
    if flagged(row):
        return False
    cp = int(row["key"].removeprefix("U+"), 16)
    for phase in CONTACT_PHASES:
        offset((raw, old), phase)
        for size in CONTACT_SIZES:
            a, b = (
                render(face, face.get_char_index(cp), size, pad=size // 4)
                for face in (raw, old)
            )
            for measure in (components, counts):
                src_ink, src_white = measure(a)
                ink, white = measure(b)
                if not large_change(ink - src_ink, white - src_white):
                    return False
            if phase == (0, 0) and not confirmed_joins(a, b):
                return False
    return True


def report(admin, before, tables):
    """Derive the selection independently of the revision ledger."""
    first, second = (list(tsv(path)) for path in tables)
    old = candidates(first)
    new = candidates(second)
    raw, trial = ft.Face(str(admin)), ft.Face(str(before), index=1)
    selected = sorted(k for k, v in old.items() if priority(raw, trial, v))
    edits = recipes()
    check(set(old) | {"GJ005190"} == set(edits), "Unexpected initial selection")
    check(
        selected == sorted(k for k, v in edits.items() if v["priority"]),
        "Priority set changed",
    )
    check(not new, "Large changes remain in 0.007")
    warnings = [{r["id"] for r in rows if flagged(r)} for rows in (first, second)]
    return {
        "candidates_before": sorted(old),
        "candidates_after": sorted(new),
        "priority": selected,
        "cleared": sorted(warnings[0] - warnings[1]),
        "added": sorted(warnings[1] - warnings[0]),
    }


def counters(admin, proof, edits=None, labels=COUNTERS):
    """Keep the 256 px warnings and inspect the same gaps at higher resolution."""
    raw = ft.Face(str(admin))
    new = ft.Face(str(proof), index=1)
    result = {}
    if edits is None:
        edits = recipes()
    for label, entry in edits.items():
        if label not in labels:
            continue
        cp = entry["cp"]
        result[label] = {
            size: [
                counts(render(face, face.get_char_index(cp), size, pad=size // 16))[1]
                for face in (raw, new)
            ]
            for size in (256, 384, 512, 1024, 2048)
        }
    return result


def scan(admin, previous, current, out, base, trial):
    """Write full GJ reports before deriving a version-specific selection."""
    base_version, base_sha = base
    version, digest = trial
    check(admin.name == ADMIN and sha(admin) == DIGESTS[ADMIN], "Unexpected original")
    before, after = previous / FILENAME, current / FILENAME
    check(sha(before) == base_sha and sha(after) == digest, "Unexpected proof")
    out.mkdir(parents=True, exist_ok=False)
    tables = []
    results = {}
    for revision, font in ((base_version, before), (version, after)):
        tables.append(out / f"{revision}-GJ.tsv")
        results[revision] = compare_face(admin.parent, font, "Sans", tables[-1])
    return results, tables


def save(out, results):
    (out / "screening.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf8"
    )


def run(admin, previous, current, out):
    results, tables = scan(
        admin, previous, current, out, (BASE_VERSION, BASE_SHA), (VERSION, FONT_SHA)
    )
    results.update(report(admin, previous / FILENAME, tables))
    results["counters_reference_and_proof"] = counters(admin, current / FILENAME)
    save(out, results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("admin", type=Path, help="Path to acgjm.ttf")
    parser.add_argument("previous", type=Path, help="Study Sans 0.006 directory")
    parser.add_argument("current", type=Path, help="Study Sans 0.007 directory")
    parser.add_argument(
        "out", type=Path, help="New directory for the report and the two TSVs"
    )
    run(**vars(parser.parse_args()))
