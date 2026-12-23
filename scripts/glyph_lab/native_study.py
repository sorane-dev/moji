"""Paired multiresolution fit and independent checks on geometry and new sizes."""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from adaptive_study import acquire
from collect_study import retain
from comparison import read
from contours import issue_counts
from cross_size import EXTRA, GRID, more_sizes
from display_fit import LARGE, scan
from fidelity import Master
from grid_data import UNTOUCHED
from highres import ACGJM, IPAMJ
from large_input_study import frozen as original
from metrics import save_json
from native_fit import MIX, RECIPES, ROUNDS, recover
from outline import compile_otf
from precision import SIZE
from prepare import digest
from qa_data import load
from quality import SIZES, compare
from scale_collect import AUX, PANELS
from scale_data import INTERMEDIATE
from scale_sensors import SMALL
from vector_distance import TOOL, aggregate, review

LABEL = "native13"
CALIBRATION = "cal_validation"
STRIDE = 4
COHORTS = ("gj", "ivs", "scale_gj", "view_gj", "cal_gj", "cal_test", CALIBRATION)


def parameterization(root):
    return {
        "start": original(root),
        "rounds": ROUNDS,
        "mix": {str(s): v for s, v in MIX.items()},
        "choices": list(RECIPES),
        "library": list(ft.version()),
        "grid": GRID,
        "winner": LABEL,
        "inputs": list(PANELS),
        "untrained": list(INTERMEDIATE),
        "geometry": digest(TOOL),
        "validation_stride": STRIDE,
    }


def frozen(root):
    p = root / "native/selection.json"
    plan = read(p)
    if (
        plan["config"] != parameterization(root)
        or plan["recipe"] not in RECIPES
        or plan["recipe"] != min(RECIPES, key=plan["scores"].get)
    ):
        raise ValueError("changed native fit")
    return plan["recipe"], digest(p)


def data(root, part, *, sample=False):
    base = root / "large-input" / part
    rows, teacher, ordering = load(root, part)
    src = ACGJM if part.endswith("gj") else IPAMJ
    info = read(base / "raw512.json")
    if (
        info["selection"] != original(root)
        or info["ordering"] != ordering
        or [r["id"] for r in info["rows"]] != teacher.ids
    ):
        raise ValueError("stale 512 outline cache")
    with gzip.open(base / "raw512.json.gz", "rt") as f:
        incoming = json.load(f)
    if incoming["side"] != SIZE or len(incoming["paths"]) != len(rows):
        raise ValueError("wrong 512 paths")
    if sample:
        if part != CALIBRATION:
            raise ValueError("sampling only in calibration")
        rows = rows[::STRIDE]
        teacher = Master(src, rows)
        incoming["paths"] = incoming["paths"][::STRIDE]
    requests = {s: np.arange(len(rows)) for s in PANELS}
    images = acquire(teacher, requests)
    return rows, teacher, src, ordering, incoming, images


def analyze(
    folder,
    label,
    src,
    rows,
    teacher,
    order,
    tiles,
    batch,
    record,
    token,
    *,
    sample=False,
    grid=GRID,
):
    folder.mkdir(parents=True, exist_ok=True)
    font = folder / f"{label}.otf"
    if font.exists():
        raise FileExistsError(font)
    n = len(rows)
    dest = folder / f"{label}.json.gz"
    with gzip.open(dest, "wt", compresslevel=1) as f:
        json.dump(batch, f)
    if grid == GRID:
        out, amount, over = compile_otf(
            batch,
            SIZES,
            font_args=["--upem", str(GRID), "--no-simplify"],
            font_output=font,
        )
    else:
        from dense_fit import emit

        out, amount, over = emit(batch, SIZES, grid, False, font)
    primary = {s: tiles[s] for s in SIZES}
    report = issue_counts(compare(primary, out, over, teacher.ids))
    report.update(
        grid=grid,
        bytes=amount,
        ordering=order,
        correction=record["correction"],
        selection=token,
        paths=digest(dest),
        font=digest(font),
    )
    save_json(folder / f"{label}.json", report)
    for s, x in out.items():
        x.tofile(folder / f"{label}-{s}.raw")
    save_json(
        folder / f"{label}-moves.json",
        {
            **record,
            "selection": token,
            "ordering": order,
            "paths": digest(dest),
            "order": [r["id"] for r in rows],
        },
    )
    extra = more_sizes(teacher, font, teacher.ids, EXTRA)
    small = more_sizes(teacher, font, teacher.ids, SMALL)
    req = {s: np.arange(n) for s in AUX}
    result = retain(report, extra, small, req, teacher.ids, rows)
    geom = review(src, teacher.gids, font, teacher.ids)
    stats = aggregate(geom)
    save_json(
        folder / f"{label}-geometry.json",
        {
            "rows": geom,
            "metrics": stats,
            "source": digest(src),
            "font": digest(font),
            "binary": digest(TOOL),
        },
    )
    transfer = more_sizes(teacher, font, teacher.ids, INTERMEDIATE)
    save_json(folder / f"{label}-transfer.json", transfer)
    save_json(folder / f"{label}-aux.json", {"extra": extra, "small": small})
    result.update(
        native=report["sizes"]["256"]["iou"],
        native512=extra["sizes"]["512"]["iou"],
        untrained=transfer["passed"],
        geometry=stats,
        bytes=amount,
    )
    if not sample:
        heldout = more_sizes(teacher, font, teacher.ids, UNTOUCHED)
        save_json(folder / f"{label}-heldout.json", heldout)
        result["untouched"] = heldout["passed"]
        result["display_failures"] = scan(str(font), n, LARGE)
    save_json(folder / f"{label}-summary.json", result)
    print(
        label,
        n,
        result["all"]["all"],
        result["untrained"],
        result.get("untouched"),
        round(result["native512"], 6),
        round(stats["mean"]["mean"], 6),
        round(stats["vector_iou"]["mean"], 6),
        result["acquisition_misses"][:10],
        flush=True,
    )
    return result


def grade(result):
    counts = result["all"]
    n = counts["n"]
    stats = result["geometry"]
    return (
        (n - counts["all"]) * 2
        + (n - counts["primary"]) * 3
        + 0.10 * (n - result["untrained"])
        + n
        * (
            4 * stats["mean"]["mean"]
            + 0.02 * stats["peak"]["mean"]
            + 0.05 * stats["angle"]["mean"]
            + 90 * (1 - stats["vector_iou"]["mean"])
        )
    )


def select(root):
    start = monotonic()
    cfg = parameterization(root)
    rows, teacher, src, order, initial, images = data(root, CALIBRATION, sample=True)
    folder = root / "native/validation"
    scores = {}
    sources = {}
    for key in RECIPES:
        batch, moves = recover(root, initial, images, key, screen=False, verbose=True)
        result = analyze(
            folder,
            key,
            src,
            rows,
            teacher,
            order,
            images,
            batch,
            moves,
            None,
            sample=True,
        )
        scores[key] = grade(result)
        sources[key] = digest(folder / f"{key}-summary.json")
        print("validation", key, scores[key], round(monotonic() - start, 2), flush=True)
    choice = min(RECIPES, key=scores.get)
    save_json(
        root / "native/selection.json",
        {
            "config": cfg,
            "recipe": choice,
            "scores": scores,
            "reports": sources,
            "winner": LABEL,
            "inputs": list(PANELS),
        },
    )
    print("selected", frozen(root), flush=True)


def audit(root, part):
    key, token = frozen(root)
    rows, teacher, src, order, initial, images = data(root, part)
    batch, moves = recover(root, initial, images, key, verbose=True)
    result = analyze(
        root / "native" / part,
        LABEL,
        src,
        rows,
        teacher,
        order,
        images,
        batch,
        moves,
        token,
    )
    if result["display_failures"]:
        raise ValueError("new display failure")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("part", choices=("select", *COHORTS))
    a = ap.parse_args()
    if a.part == "select":
        select(a.root)
    else:
        audit(a.root, a.part)
