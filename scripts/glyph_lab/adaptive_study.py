"""Benchmark sparse requests. Select from MJ validation only, then lock the plan."""

import argparse
import gzip
import json
import tempfile
import time
from pathlib import Path

import numpy as np
from adaptive import (
    BUDGETS,
    POLICIES,
    completed,
    frozen,
    mix,
    ranking,
    ranking_csv,
    risk,
    schedule,
)
from comparison import assemble, read
from contours import issue_counts
from cross_size import GRID, more_sizes
from metrics import save_json
from outline import compile_otf, set_origin
from prepare import render
from qa_data import cache, candidates
from quality import SIZES, compare, metrics
from scale_sensors import Sensors
from scale_study import HOLDOUT, config
from voting import COHORTS, LEVELS, binarize

FRESH = ("fresh_ivs", "fresh_gj")
CALIBRATION_TESTS = (
    "cal_test",
    "cal_gj",
    "view_test",
    "view_gj",
    "integral_ivs",
    "integral_gj",
)


def select(root):
    output = root / "adaptive"
    output.mkdir(exist_ok=True)
    sensors = Sensors(root)
    scores = {p: 0 for p in POLICIES}
    curve = {}
    for part in COHORTS:
        _, teacher, tiles = candidates(root, part)
        raw = teacher.images(256)
        logits = sensors.infer(raw, LEVELS, tiles)
        plans = risk(logits, POLICIES)
        error = np.stack(
            [
                [
                    metrics(a, b)["changed"]
                    for a, b in zip(teacher.images(s), binarize(logits[s]), strict=True)
                ]
                for s in LEVELS
            ],
            axis=1,
        ).astype(bool)
        curve[part] = {}
        for name, value in plans.items():
            ranks = ranking(value)
            left = []
            for fraction in BUDGETS:
                # Proxy score: how many glyphs have an unresolved discrepancy?
                failures = np.any(error & (ranks >= round(fraction * len(raw))), axis=1)
                left.append(int(failures.sum()))
            scores[name] += sum(left)
            curve[part][name] = left
        print(
            part, "initial", int(np.any(error, axis=1).sum()), curve[part], flush=True
        )
    winner = min(scores, key=scores.get)
    d = {
        "base": config(root, "scale1"),
        "budgets": list(BUDGETS),
        "calibration": list(POLICIES[winner]),
        "winner": winner,
        "scores": scores,
        "unresolved": curve,
    }
    plan = output / "selection.json"
    if plan.exists() and read(plan) != d:
        raise ValueError("refusing to change selected acquisition policy")
    save_json(plan, d)
    print(winner, scores, flush=True)


def acquire(teacher, requested):
    """Stand-in for a caller supplying just the chosen observations."""
    given = {}
    for s, indices in requested.items():
        set_origin(teacher.face, s)
        glyphs = [render(teacher.face, teacher.gids[i], s) for i in indices]
        given[s] = np.stack(glyphs) if glyphs else np.empty((0, s, s), np.uint8)
    return given


def trials(raw, logits, paths, side, ranks, provider, budgets=BUDGETS):
    previous = None
    for fraction in (0.0, *budgets, 3.0, None):
        if fraction is None:
            name = "fixed24"
            req = {s: np.arange(len(raw) if s == 24 else 0) for s in LEVELS}
        else:
            name = f"q{round(fraction * 100):03d}"
            req = schedule(ranks, round(fraction * len(raw)))
        planes = mix(raw, logits, req, provider(req))
        batch, codes = completed(paths, side, planes, previous)
        previous = planes, batch, codes
        yield name, batch, codes, req


def exposure(req, result):
    used = set()
    observed = 0
    failed = 0
    missing = 0
    not_observed = 0
    for s, indices in req.items():
        used.update(indices)
        covered = np.zeros(len(result["rows"]), bool)
        covered[indices] = True
        observed += len(indices)
        for i, row in enumerate(result["rows"]):
            m = row[str(s)]
            if m["changed"] or m["overflow"]:
                if covered[i]:
                    failed += 1
                else:
                    not_observed += 1
            if m["lost"]:
                missing += 1
    return {
        "requested": observed,
        "glyphs": len(used),
        "by_size": {str(s): len(v) for s, v in req.items()},
        "failed_requested": failed,
        "failed_not_requested": not_observed,
        "missing": missing,
    }


def audit(root, part, grid=False, confidence=False, cells=False):
    start = time.monotonic()
    mode = (
        "cells"
        if cells
        else "confidence"
        if confidence
        else "grid"
        if grid
        else "adaptive"
    )
    folder = root / mode / part
    folder.mkdir(parents=True, exist_ok=True)
    rows, teacher, tiles = candidates(root, part)
    paths, side, stamp = cache(root, part)
    raw = teacher.images(256)
    if cells:
        from cell_stack import infer

        logits, values, policy = infer(root, raw, tiles)
    elif confidence:
        from confidence import infer

        logits, values, policy = infer(root, raw, tiles)
    elif grid:
        from grid_sensors import Grid, scores

        network = Grid(root)
        policy = network.policy
        logits = network.infer(raw, LEVELS, tiles)
        values = scores(logits)[policy]
    else:
        policy = frozen(root)
        logits = Sensors(root).infer(raw, LEVELS, tiles)
        values = risk(logits, [policy])[policy]
    ranks = ranking(values)
    ranking_csv(folder / "ranking.csv", teacher.ids, ranks, values)
    print(part, "requests", len(rows), round(time.monotonic() - start, 1), flush=True)
    groups = {}
    usage = {}
    other = {}
    # No measurements are fed into the proposal loop. Rendering intermediate
    # reference masks for grading happens after every candidate has been made.
    budgets = (*BUDGETS, 1.5, 2.0) if (confidence or cells) else BUDGETS
    frozen_batches = list(
        trials(
            raw, logits, paths, side, ranks, lambda req: acquire(teacher, req), budgets
        )
    )
    refs = {s: teacher.images(s) for s in SIZES}
    for name, batch, codes, req in frozen_batches:
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            path = Path(tmp) / "output.otf"
            outputs, size, over = compile_otf(
                batch,
                SIZES,
                font_args=["--upem", str(GRID), "--no-simplify"],
                font_output=path,
            )
            result = issue_counts(compare(refs, outputs, over, teacher.ids))
            usage[name] = exposure(req, result)
            result.update(
                ordering=stamp,
                grid=GRID,
                bytes=size,
                correction=codes.tolist(),
                usage=usage[name],
                policy=policy,
            )
            groups[name] = result
            save_json(folder / f"{name}.json", result)
            if name == "q025" or (
                (grid or confidence or cells) and name in ("q000", "q100", "q300")
            ):
                with gzip.open(
                    folder
                    / ("quarter.json.gz" if name == "q025" else f"{name}.json.gz"),
                    "wt",
                    compresslevel=1,
                ) as handle:
                    json.dump(batch, handle)
            if (
                name in ("q000", "q100")
                if grid or confidence or cells or part in FRESH
                else name in ("q000", "q025", "q100", "q300", "fixed24")
            ):
                other[name] = more_sizes(teacher, path, teacher.ids)
                save_json(folder / "independent.json", other)
            print(
                part,
                name,
                "requests",
                usage[name]["by_size"],
                "passed",
                result["passed"],
                "additional",
                other.get(name, {}).get("passed"),
                "failed requested",
                usage[name]["failed_requested"],
                "seconds",
                round(time.monotonic() - start, 1),
                flush=True,
            )
    compare_previous = cells or confidence or (grid and part not in CALIBRATION_TESTS)
    if compare_previous:
        for key in ("q000", "q100", "q300", "fixed24"):
            prior = read(
                root
                / ("confidence" if cells else "grid" if confidence else "adaptive")
                / part
                / f"{key}.json"
            )
            if prior["ordering"] != stamp or (
                key == "q300" and groups[key]["rows"] != prior["rows"]
            ):
                raise ValueError("inconsistent comparison or four-observation endpoint")
            groups["prior_" + key] = prior
    summary = assemble(
        rows,
        groups,
        ["q000", "fixed24", *(["prior_q100"] if compare_previous else [])],
        "q100",
    )
    summary["usage"] = usage
    summary["extra"] = {key: v["passed"] for key, v in other.items()}
    summary["policy"] = policy
    save_json(folder / "summary.json", summary)


def verify(root, grid=False):
    scope = "grid" if grid else "adaptive"
    for part in (*FRESH, "gj") if grid else HOLDOUT:
        modes = ("grid1", "grid4") if grid else ("scale1", "scale4")
        for name, mode in zip(("q000", "q300"), modes, strict=True):
            folder, method = root / mode / part, "initial"
            adaptive = read(root / scope / part / f"{name}.json")
            baseline = read(folder / f"{method}.json")
            if (
                adaptive["rows"] != baseline["rows"]
                or adaptive["ordering"] != baseline["ordering"]
                or adaptive["bytes"] != baseline["bytes"]
            ):
                raise ValueError(f"endpoints differ for {part} {mode}")
            if (
                not (grid and name == "q300")
                and read(root / scope / part / "independent.json")[name]
                != read(folder / "independent.json")[method]
            ):
                raise ValueError("additional renders differ at endpoints")
        print(part, "both endpoints verified", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "part", choices=["select", "verify", *HOLDOUT, *FRESH, *CALIBRATION_TESTS]
    )
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--grid", action="store_true")
    modes.add_argument("--confidence", action="store_true")
    modes.add_argument("--cells", action="store_true")
    a = p.parse_args()
    if (a.grid and a.part == "select") or (
        (a.confidence or a.cells) and a.part in ("select", "verify")
    ):
        p.error("use grid_sensors.py or confidence.py for separate model selection")
    if a.part == "select":
        select(a.root)
    elif a.part == "verify":
        verify(a.root, a.grid)
    else:
        audit(a.root, a.part, a.grid, a.confidence, a.cells)
