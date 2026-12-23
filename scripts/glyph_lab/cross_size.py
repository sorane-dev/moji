"""Verify a four-view reconstruction on supplied and unseen rendering sizes.

This protocol measures *fit* on 24, 48, 128 and 256. It does not represent
single-image inference. The other six sizes are inaccessible to the optimizer.
"""

import argparse
import gzip
import json
import tempfile
import time
from pathlib import Path

import freetype as ft
import numpy as np
from comparison import assemble, read
from contours import VARIANTS, extract, issue_counts, load_edge
from metrics import save_json
from outline import compile_otf, set_origin
from polish import BINARY, evaluate, fit, grades, likeness, restore_topology
from prepare import ROOT, digest, render
from qa_data import cache, load
from quality import SIZES, aggregate, compare, metrics

EXTRA = (32, 40, 64, 96, 192, 512)
GRID = 4096
SEGMENTS = 192
PARTS = ("validation", "supplement", "other_mj", "other_gj", "novel", "gj")


def recipe(root):
    return {
        "grid": GRID,
        "winner": "aligned",
        "inputs": list(SIZES),
        "heldout": list(EXTRA),
        "steps": 3,
        "rounds": 14,
        "variants": [list(a) for a in VARIANTS[:3]],
        "force": 160.0,
        "pull": 0.0,
        "edge": digest(root / "edge8-wide.npz"),
        "solver": digest(BINARY),
        "renderer": digest(ROOT / "target/release/examples/glyph_lab_otf"),
    }


def frozen(root):
    plan = read(root / "cross/selection.json")
    if recipe(root) != plan:
        raise ValueError("incompatible multiscale reconstruction")
    return plan


def fit_targets(batch, observed):
    masks, _, over = evaluate(batch, GRID)
    return restore_topology(
        batch, GRID, observed, masks, over, force=160.0, rounds=14, pull=0.0
    )


def signature(batch, target):
    rendered, _, over = evaluate(batch, GRID)
    return grades(target, rendered, over)[0], likeness(target[256], rendered[256])


def reconcile(seed, targets, alternate):
    """Use a different tracing tolerance only for unresolved glyphs."""
    best, codes, log = fit_targets(seed, targets)
    costs, similarity = signature(best, targets)
    retry = []
    for k in range(1, min(3, len(VARIANTS))):
        failed = np.flatnonzero(costs)
        if not len(failed):
            break
        retry.append(failed)
        alternative = alternate(failed, k)
        subset = {s: targets[s][failed] for s in SIZES}
        fresh = fit({"paths": alternative, "side": seed["side"]}, subset[256], GRID)
        adjusted, accepted, _ = fit_targets(fresh, subset)
        errors, native = signature(adjusted, subset)
        for j, i in enumerate(failed):
            if native[j] >= similarity[i] - 0.0015 and (errors[j], -native[j]) < (
                costs[i],
                -similarity[i],
            ):
                best["paths"][i] = adjusted["paths"][j]
                costs[i] = errors[j]
                similarity[i] = native[j]
                codes[i] = (k * 100) + accepted[j]
    return best, codes, log, [len(t) for t in retry]


def project(root, images):
    """Infer from aligned PNG observations only, with no input font."""
    frozen(root)
    params = load_edge(root / "edge8-wide.npz")[1]
    raw = images[256]
    if (
        set(images) != set(SIZES)
        or not len(raw)
        or any(
            images[s].shape != (len(raw), s, s) or images[s].dtype != np.uint8
            for s in SIZES
        )
    ):
        raise ValueError("expected aligned 24/48/128/256 views")
    paths = []
    shifts = []
    for start in range(0, len(raw), SEGMENTS):
        block = {s: images[s][start : start + SEGMENTS] for s in SIZES}

        def from_input(ids, k, observed=block[256]):
            return extract(observed[ids], params, 1, variants=[VARIANTS[k]])[0]

        seed = fit(
            {"paths": list(from_input(slice(None), 0)), "side": 2048}, block[256], GRID
        )
        result, codes, _, _ = reconcile(seed, block, from_input)
        paths.extend(result["paths"])
        shifts.extend(codes.tolist())
    return {"side": 2048, "paths": paths}, np.asarray(shifts)


def fit_cached(root, part, images, folder, ordering):
    paths, side, order = cache(root, part)
    if ordering != order or side != 2048:
        raise ValueError("unexpected vector seed")
    count = len(images[256])
    estimates, aligned, codes = [], [], []
    history = []
    for start in range(0, count, SEGMENTS):
        sl = slice(start, start + SEGMENTS)
        targets = {s: images[s][sl] for s in SIZES}
        seed = fit({"paths": paths[0][sl], "side": side}, targets[256], GRID)
        estimates.extend(seed["paths"])
        adjusted, moves, log, retries = reconcile(
            seed,
            targets,
            lambda ids, k, offset=start: [paths[k][offset + i] for i in ids],
        )
        codes.extend(moves.tolist())
        aligned.extend(adjusted["paths"])
        history.append({"offset": start, "remaining": log, "retry": retries})
        print(part, start, len(targets[256]), log, retries, flush=True)
    batches = {
        "trace": {"side": side, "paths": paths[0]},
        "high": {"side": side, "paths": estimates},
        "aligned": {"side": side, "paths": aligned},
    }
    for key, filename in (("high", "high"), ("aligned", "selected")):
        with gzip.open(
            folder / (filename + ".json.gz"), "wt", compresslevel=1
        ) as handle:
            json.dump(batches[key], handle)
    save_json(folder / "iterations.json", history)
    return batches, codes


def more_sizes(teacher, font, ids, sizes=EXTRA):
    """Measure fresh sizes independently. Count reference clipping explicitly."""
    out = {"sizes": {}, "changed": {}}
    valid = np.ones(len(ids), bool)
    face = ft.Face(str(font))
    gids = [face.get_char_index(0xF0000 + i) for i in range(len(ids))]
    for s in sizes:
        set_origin(teacher.face, s)
        set_origin(face, s)
        stats = []
        clipped, overflow = [], []
        failures = []
        for i, (a, b) in enumerate(zip(teacher.gids, gids, strict=True)):
            truth = render(teacher.face, a, s, clipped)
            mask = render(face, b, s, overflow)
            item = metrics(truth, mask)
            stats.append(item)
            if (
                item["changed"]
                or (overflow and overflow[-1] == b)
                or (clipped and clipped[-1] == a)
            ):
                valid[i] = False
                failures.append(ids[i])
        out["sizes"][str(s)] = {
            **aggregate(stats),
            "source_clipped": len(clipped),
            "overflow": len(overflow),
        }
        out["changed"][str(s)] = failures
    out["passed"] = int(valid.sum())
    return out


def audit(root, part):
    start = time.monotonic()
    folder = root / "cross" / part
    folder.mkdir(exist_ok=True, parents=True)
    plan = root / "cross/selection.json"
    if not plan.exists() and part == "validation":
        save_json(plan, recipe(root))
    cfg = frozen(root)
    rows, teacher, ordering = load(root, part)
    images = {s: teacher.images(s) for s in SIZES}
    batches, codes = fit_cached(root, part, images, folder, ordering)
    reports = {}
    extra = {}
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        for name, batch in batches.items():
            grid = 2048 if name == "trace" else GRID
            font = Path(scratch) / f"{name}.otf"
            masks, nbytes, over = compile_otf(
                batch,
                SIZES,
                font_args=["--upem", str(grid), "--no-simplify"],
                font_output=font,
            )
            report = issue_counts(compare(images, masks, over, teacher.ids))
            report.update(
                bytes=nbytes,
                ordering=ordering,
                grid=grid,
                correction=codes if name == "aligned" else [0] * len(codes),
                observations=list(SIZES) if name == "aligned" else [256],
            )
            for s, tiles in masks.items():
                tiles.tofile(folder / f"{name}-{s}.raw")
            save_json(folder / f"{name}.json", report)
            reports[name] = report
            print(
                part,
                name,
                "fit",
                report["passed"],
                report["sizes"]["256"]["iou"],
                nbytes,
                flush=True,
            )
            del masks
        summary = assemble(rows, reports, ["trace", "high"], cfg["winner"])
        save_json(folder / "fit.json", summary)
        for name in batches:
            check = more_sizes(teacher, Path(scratch) / f"{name}.otf", teacher.ids)
            extra[name] = check
            save_json(folder / "independent.json", extra)
            print(
                part,
                name,
                "six unseen sizes",
                check["passed"],
                [r["changed"] for r in check["sizes"].values()],
                flush=True,
            )
    summary.update(
        heldout={
            k: {"passed": v["passed"], "sizes": v["sizes"]} for k, v in extra.items()
        },
        seconds=time.monotonic() - start,
    )
    save_json(folder / "summary.json", summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("parts", nargs="+", choices=PARTS)
    a = p.parse_args()
    for part in a.parts:
        audit(a.root, part)
