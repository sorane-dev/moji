"""Audit raster distinctions at 72 design positions and 16 additional validation positions."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import freetype as ft
import numpy as np
from bunsen_gothic.proof_metrics import SIZES, shifted, variant_pairs
from fontTools.ttLib import TTFont
from mincho_quality import PHASES
from noto_parts import check, sha

STUDY = "BunsenStudySerif-Regular.otc"
STUDY_SHA = "62c60c82e15de5111c20d39d16f3922ecda3e5bac0da6bffd2419adf33079e9e"
LEDGER_SHA = "d96f727874056ef19a416dec9236eb1a1ba46273edd727932c4addb7d2c30466"

GRID = tuple(product(range(-24, 33, 8), repeat=2))
# Distinct from the regular eighth-pixel design grid.
OTHER = (
    (-29, -13),
    (-19, 17),
    (6, -27),
    (13, 21),
    (25, 3),
    (-3, 31),
    (29, -21),
    (-10, 5),
)
# Stratified, off-grid positions never used by the placement search.
HOLDOUT = (
    (-31, -23),
    (-27, -10),
    (-21, 9),
    (-18, 28),
    (-14, -30),
    (-2, -5),
    (-12, 13),
    (-7, 18),
    (1, -19),
    (11, -15),
    (7, 2),
    (15, 25),
    (24, -25),
    (20, -3),
    (30, 11),
    (17, 23),
)
SETS = (("grid", GRID), ("extra", OTHER), ("validation", HOLDOUT))
SAMPLES = tuple(size for size in SIZES if size <= 64)
CUTS = (0, 96, 128, 160)


def ledger(path):
    with path.open(encoding="utf8", newline="") as fp:
        return {
            int(r["gid"]): r
            for r in csv.DictReader(fp, delimiter="\t")
            if r["face"] == "MJ"
        }


def all_pairs(before, after, proof):
    check(
        before.keys() <= after.keys()
        and all(
            set(before[i]["keys"].split(" | ")) <= set(after[i]["keys"].split(" | "))
            for i in before
        ),
        "004 GID mapping changed",
    )
    with TTFont(proof, fontNumber=0, lazy=True) as font:
        pairs = [(a, b) for a, b in variant_pairs(font) if a in before and b in before]
    check(len(pairs) == 8267, "Variation groups changed")
    return pairs


def inspect(inputs):
    old, proof, pairs = inputs
    faces = ft.Face(str(old)), ft.Face(str(proof))
    counts = Counter()
    new = []
    for i, j in pairs:
        for group, phases in SETS:
            for size, phase in product(SAMPLES, phases):
                a, b = (shifted(faces[1], gid, size, phase) for gid in (i, j))
                if np.array_equal(a, b):
                    matches = CUTS
                else:
                    matches = tuple(
                        c for c in CUTS[1:] if np.array_equal(a >= c, b >= c)
                    )
                if not matches:
                    continue
                x, y = (shifted(faces[0], gid, size, phase) for gid in (i, j))
                for cut in matches:
                    counts[group, "equal"] += 1
                    same = (
                        np.array_equal(x >= cut, y >= cut)
                        if cut
                        else np.array_equal(x, y)
                    )
                    if not same:
                        new.append((group, i, j, size, *phase, cut))
    return counts, new


def run(study, proof, out, jobs):
    old = study / STUDY
    check(
        sha(old) == STUDY_SHA and sha(study / "DATA/Serif.tsv") == LEDGER_SHA,
        "Expected 004",
    )
    before = ledger(study / "DATA/Serif.tsv")
    after = ledger(proof.parent / "DATA/Serif.tsv")
    pairs = all_pairs(before, after, proof)
    check(
        set(PHASES) <= set(GRID) and len(set(GRID + OTHER + HOLDOUT)) == 88,
        "Wrong phase sets",
    )
    tasks = [(old, proof, pairs[i : i + 32]) for i in range(0, len(pairs), 32)]
    totals = Counter()
    records = []
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for counts, new in pool.map(inspect, tasks):
            totals.update(counts)
            records.extend(new)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "pixel-review.tsv").open("w", encoding="utf8", newline="") as fp:
        w = csv.writer(fp, delimiter="\t", lineterminator="\n")
        w.writerow(
            [
                "set",
                "gid_a",
                "gid_b",
                "px",
                "dx_64",
                "dy_64",
                "threshold",
                "first",
                "second",
            ]
        )
        for r in records:
            w.writerow([*r, after[r[1]]["keys"], after[r[2]]["keys"]])
    report = {
        "compared_to": STUDY_SHA,
        "proof": sha(proof),
        "review_sha256": sha(out / "pixel-review.tsv"),
        "pairs": len(pairs),
        "sizes": SAMPLES,
        "cuts": CUTS,
    }
    for group, phases in SETS:
        cases = [r for r in records if r[0] == group]
        report[group] = {
            "phases_64ths": phases,
            "conditions": len(phases) * len(SAMPLES) * len(CUTS) * len(pairs),
            "equal": totals[group, "equal"],
            "new": len(cases),
            "affected_pairs": len({(r[1], r[2]) for r in cases}),
            "by_size": dict(Counter(r[3] for r in cases)),
            "by_threshold": dict(Counter(r[6] for r in cases)),
        }
    (out / "pixel-review.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf8"
    )
    check(
        all(r[-1] and (r[4], r[5]) not in PHASES for r in records),
        "Grayscale or baseline regression",
    )
    print({g: report[g]["by_size"] for g, _ in SETS}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("proof", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    run(args.study, args.proof, args.output, args.jobs)
