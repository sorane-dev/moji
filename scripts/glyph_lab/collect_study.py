"""Evaluate acquisition cost, fit, and transfer independently on withheld glyphs."""

import argparse
import csv
import gzip
import json
import tempfile
from pathlib import Path
from time import monotonic

import numpy as np
from adaptive_study import acquire
from comparison import read
from contours import issue_counts
from cross_size import EXTRA, GRID, more_sizes
from metrics import save_json
from outline import compile_otf
from prepare import digest
from qa_data import load
from quality import SIZES, compare
from scale_collect import AUX, LIMIT, PASSES, correct
from scale_data import INTERMEDIATE
from scale_requests import frozen, request, schedule
from scale_sensors import SMALL
from scale_study import HOLDOUT

BUDGETS = {"fixed16": (16,), "one": 1, "two": 2, "three": 3, "ten": EXTRA, "all": AUX}


def query(rank, cost):
    n = len(rank)
    if isinstance(cost, int):
        return schedule(rank, n * cost)
    return {s: np.arange(n if s in cost else 0) for s in AUX}


def write_order(path, names, rank, scores, count=None):
    if scores.shape != rank.shape or scores.shape != (len(names), len(AUX)):
        raise ValueError("invalid schedule")
    with path.open("w", encoding="utf8", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(["request", "glyph", "size", "risk_score"])
        for j, ix in enumerate(np.argsort(rank.ravel())[:count], 1):
            i, k = np.unravel_index(ix, rank.shape)
            out.writerow([j, names[i], AUX[k], f"{scores[i, k]:.10g}"])


def retain(primary, extra, stress, requested, ids, meta):
    missed = {
        s: set(extra["changed"][str(s)] if s in EXTRA else stress["changed"][str(s)])
        for s in AUX
    }
    secondary = set().union(*(missed[s] for s in EXTRA))
    small = set().union(*(missed[s] for s in SMALL))
    main = {r["id"] for r in primary["rows"] if not r["pass"]}
    observed = {s: {ids[i] for i in subset} for s, subset in requested.items()}
    errors = main.union(*(missed[s] & observed[s] for s in AUX))
    expected = set(ids)
    if not main | secondary | small <= expected:
        raise ValueError("wrong supplementary cohort")

    def counts(domain):
        return {
            "n": len(domain),
            "primary": len(domain - main),
            "extra": len(domain - secondary),
            "small": len(domain - small),
            "ten": len(domain - (main | secondary)),
            "all": len(domain - (main | secondary | small)),
            "acquired": len(domain - errors),
            "requests": sum(len(domain & seen) for seen in observed.values()),
        }

    numbers = {
        "all": counts(expected),
        "by_size": {str(s): len(v) for s, v in observed.items()},
        "acquisition_misses": sorted(errors),
    }
    for label in ("regular", "cursive"):
        group = {
            r["id"]
            for r in meta
            if "cursive" in r and r["cursive"] == (label == "cursive")
        }
        if group:
            numbers[label] = counts(group)
    return numbers


def prove(root, part, policy):
    stamp = root / "collect/selection.json"
    output = {
        "ordering": digest(
            root / ("gj" if part == "gj" else f"qa/{part}") / "manifest.json"
        ),
        "selection": digest(stamp),
        "policy": policy,
        "solver": [list(s) for s in PASSES],
        "grid": GRID,
        "limit": LIMIT,
    }
    return output


def audit(root, part):
    start = monotonic()
    plan = frozen(root)
    prior = plan["config"]["prior"]["winner"]
    where = root / "scale4" / part
    folder = root / "collect" / part
    folder.mkdir(exist_ok=True)
    rows, teacher, signature = load(root, part)
    control = read(where / f"{prior}.json")
    if control["ordering"] != signature or control["passed"] != len(rows):
        raise ValueError("this study requires a perfect four-image control")
    with gzip.open(where / "selected.json.gz", "rt") as file:
        incoming = json.load(file)
    if len(incoming["paths"]) != len(rows):
        raise ValueError("missing incoming contours")
    primary = {s: teacher.images(s) for s in SIZES}
    rank, values = request(root, primary[256], incoming)
    write_order(folder / "ranking.csv", teacher.ids, rank, values)
    print(part, "request plan", round(monotonic() - start, 1), flush=True)
    experiment = prove(root, part, plan["winner"])
    if experiment["ordering"] != signature:
        raise ValueError("changed collection sample")
    cases = {}
    for name, budget in BUDGETS.items():
        needed = query(rank, budget)
        photos = acquire(teacher, needed)
        batch, moves, cost = correct(incoming, primary, needed, photos)
        del photos
        cases[name] = (needed, batch, moves, cost)
        print(
            part,
            name,
            "traced",
            np.count_nonzero(moves),
            "remaining",
            np.count_nonzero(cost),
            round(monotonic() - start, 1),
            flush=True,
        )
    # Only after finalizing all candidate contours, inspect withheld planes.
    template = read(where / "independent.json")[prior]
    small = read(where / "small.json")[prior]
    baseline = retain(control, template, small, query(rank, 0), teacher.ids, rows)
    baseline["untrained"] = read(where / "untrained.json")[prior]["passed"]
    results = {"baseline": baseline}
    unseen = {}
    for key, (req, batch, moves, cost) in cases.items():
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            font = Path(tmp) / "proof.otf"
            masks, nbytes, outside = compile_otf(
                batch,
                SIZES,
                font_args=["--upem", str(GRID), "--no-simplify"],
                font_output=font,
            )
            check = issue_counts(compare(primary, masks, outside, teacher.ids))
            check.update(**experiment, correction=moves.tolist(), bytes=nbytes)
            if check["passed"] != len(rows):
                raise ValueError("primary damage")
            for r, b in zip(check["rows"], control["rows"], strict=True):
                if (
                    r["id"] != b["id"]
                    or r["256"]["iou"] < b["256"]["iou"] - LIMIT - 1e-10
                ):
                    raise ValueError("damaged input agreement")
            extra = more_sizes(teacher, font, teacher.ids, EXTRA)
            stress = more_sizes(teacher, font, teacher.ids, SMALL)
            summary = retain(check, extra, stress, req, teacher.ids, rows)
            if np.count_nonzero(cost) != len(summary["acquisition_misses"]):
                raise ValueError("independent reload disagrees with solver")
            summary.update(
                bytes=nbytes,
                changed=int((moves > 0).sum()),
                native=check["sizes"]["256"]["iou"],
                availability={
                    str(k): v
                    for k, v in zip(teacher.ids, cost.tolist(), strict=True)
                    if v
                },
            )
            if key in ("one", "three", "ten", "all"):
                unseen[key] = more_sizes(teacher, font, teacher.ids, INTERMEDIATE)
                summary["untrained"] = unseen[key]["passed"]
                save_json(folder / "independent.json", unseen)
            results[key] = summary
            if key in ("ten", "all"):
                for s, v in masks.items():
                    v.tofile(folder / f"{key}-{s}.raw")
                save_json(folder / f"{key}.json", check)
                with gzip.open(folder / f"{key}.json.gz", "wt", compresslevel=1) as out:
                    json.dump(batch, out)
            save_json(folder / f"{key}-aux.json", {"extra": extra, "small": stress})
            save_json(
                folder / "summary.json", {"config": experiment, "results": results}
            )
            print(
                part,
                key,
                summary["all"],
                "untrained",
                summary.get("untrained"),
                "seconds",
                round(monotonic() - start, 1),
                flush=True,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=HOLDOUT)
    a = p.parse_args()
    audit(a.root, a.part)
