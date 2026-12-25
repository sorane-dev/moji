"""Find same-base MJ variants that coincide at any integer weight in the screen edition.

Compare grayscale pixels at an identical origin. Retain binary counts separately.
The baseline can allow an existing collision to disappear, never to move to another
pair, size, rendering mode or weight. See HINTING.md for scope and examples.
"""

import argparse
import json
import os
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from arc_recipe import compile_tools
from arc_variants import MODES, REF, freetype_version, render, roster
from fit_roster import require
from fontTools.ttLib import TTFont
from pan_plan import digest, read, store

WEIGHTS = range(300, 701)
SIZES = (12, 14, 16)
POLICIES = (3, 0)  # native TrueType instructions, no hinting


def intervals(weights):
    groups = []
    for w in weights:
        if groups and groups[-1][1] + 1 == w:
            groups[-1][1] = w
        else:
            groups.append([w, w])
    return groups


def summarize(items, eligible, rows, weights):
    pairs = list(items)
    same = (rows["peak"] == 0) & eligible
    per_weight = same.sum(axis=1)
    collisions = []
    for j in np.flatnonzero(same.any(axis=0)):
        ids = pairs[j]
        seqs = [" ".join(f"U+{cp:04X}" for cp in seq) for seq in items[ids]]
        collisions.append(
            {
                "gids": list(ids),
                "sequences": seqs,
                "weights": intervals(weights[k] for k in np.flatnonzero(same[:, j])),
            }
        )
    return {
        "affected_weights": int(np.count_nonzero(per_weight)),
        "max_pairs": int(per_weight.max()),
        "binary_at_400": int(
            np.count_nonzero((rows[weights.index(400)]["binary"] == 0) & eligible)
        ),
        "collisions": collisions,
    }


def check_screen(face):
    # The unhinted edition has the same roster. Testing it twice would give
    # the misleading impression that every collision had been fixed.
    require(
        all(tag in face for tag in ("glyf", "fpgm", "prep", "cvt ", "fvar")),
        "expected the Screen edition with native TrueType hints",
    )
    axes = [
        (a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in face["fvar"].axes
    ]
    require(axes == [("wght", 300, 400, 700)], "unexpected weight axis")


def sweep(font, work):
    with TTFont(font, fontNumber=0, lazy=True) as face:
        check_screen(face)
    items = roster(font)
    require(len(items) == 8267, "expected the Bunsen Mincho MJ variant roster")
    pairs = list(items)
    np.savetxt(work / "pairs.tsv", np.asarray(pairs), delimiter="\t", fmt="%d")
    compile_tools(work, ["arc_variants"])
    ref = render(work, work, "reference", font, items, [(400, REF, 0)])[0]
    eligible = ref["peak"] >= 128
    population = [(p, items[p]) for i, p in enumerate(pairs) if eligible[i]]
    require(population, "no distinct reference pairs")
    result = {
        "sha256": digest(font),
        "freetype": freetype_version(work),
        "reference_px": REF,
        "eligible": len(population),
        "population_sha256": sha256(
            json.dumps(population, separators=(",", ":")).encode()
        ).hexdigest(),
        "weights": [WEIGHTS.start, WEIGHTS.stop - 1],
        "sizes": {},
    }
    for px in SIZES:
        size = result["sizes"][str(px)] = {}
        for mode in POLICIES:
            checks = [(w, px, mode) for w in WEIGHTS]
            rows = render(work, work, "grid", font, items, checks)
            report = size[MODES[mode]] = summarize(items, eligible, rows, WEIGHTS)
            print(
                px,
                MODES[mode],
                len(report["collisions"]),
                "pairs at",
                report["affected_weights"],
                "weights",
                flush=True,
            )
    return result


def locations(report):
    for px, methods in report["sizes"].items():
        for mode, row in methods.items():
            for pair in row["collisions"]:
                for lo, hi in pair["weights"]:
                    require(
                        lo in WEIGHTS and hi in WEIGHTS and lo <= hi,
                        "invalid weight interval",
                    )
                    for w in range(lo, hi + 1):
                        yield px, mode, tuple(pair["sequences"]), w


def check(current, baseline):
    for key in ("reference_px", "eligible", "population_sha256", "weights"):
        require(current[key] == baseline[key], f"changed comparison set: {key}")
    for sample in (current, baseline):
        require(
            {px: set(row) for px, row in sample["sizes"].items()}
            == {str(px): {MODES[m] for m in POLICIES} for px in SIZES},
            "incomplete comparison grid",
        )
    new = sorted(set(locations(current)) - set(locations(baseline)))
    if new:
        raise ValueError(f"{len(new)} new exact collisions, first: {new[0]}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path, help="Bunsen Mincho Screen OTC")
    p.add_argument("report", type=Path)
    p.add_argument(
        "--baseline",
        type=Path,
        help="reject new exact collisions relative to this report",
    )
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    if args.jobs < 1:
        p.error("use a positive number of jobs")
    if args.report.resolve() in {x.resolve() for x in (args.font, args.baseline) if x}:
        p.error("the report must be separate from the inputs")
    before = read(args.baseline) if args.baseline else None
    os.environ["OMP_NUM_THREADS"] = str(args.jobs)
    with TemporaryDirectory() as folder:
        results = sweep(args.font, Path(folder))
    store(args.report, results)
    if before is not None:
        check(results, before)
        print(
            f"No new exact collisions (FreeType {before['freetype']} -> {results['freetype']})"
        )
