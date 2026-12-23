"""Recover one outline from an editor tile or a 128px FreeType observation."""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

import numpy as np
import raster_low
import raster_net
import torch
from comparison import assemble, read
from contours import VARIANTS, extract, issue_counts, load_edge
from coverage_net import enhance
from cross_size import GRID
from enhance_study import editor_images, recipe
from enhance_study import frozen as previous
from highres import ACGJM, IPAMJ
from metrics import save_json
from pin_study import correct
from polish import evaluate
from prepare import digest
from qa_data import load
from quality import SIZES, compare
from raster_net import MODES
from restore import FORMATS, inputs
from scale_study import HOLDOUT
from voting import binarize, fit_signs

COHORTS = ("validation", "supplement")
METHODS = ("previous", "transferred", "joint", "blend")


def data(root, part, m):
    if part in ("gj", "validation"):
        return inputs(root, part, m)
    rows, ref, sig = load(root, part)
    if m == "ft128":
        return rows, ref.images(128), ref, sig
    font = ACGJM if part == "scale_gj" else IPAMJ
    x = editor_images(rows, FORMATS[m][0], font)
    return rows, x, ref, sig


def fingerprint(root, m):
    names = [
        "raster-model/restore.npz",
        "raster-model/low24.npz",
        "raster-model/low48.npz",
        f"enhanced/{m}/selection.json",
        "cross/selection.json",
        "pinned/selection.json",
    ]
    return {
        "base": recipe(root, m),
        "mode": m,
        "grid": GRID,
        "assets": {key: digest(root / key) for key in names},
    }


def frozen(root, m):
    selection = read(root / f"bridge/{m}/selection.json")
    if (
        selection["config"] != fingerprint(root, m)
        or selection["winner"] not in METHODS
    ):
        raise ValueError("mismatched raster transfer plan")
    return selection


def high_signs(m, x, old, new, method):
    """No target plane except an exact 128px observation for ft128."""
    if method == "transferred":
        level = old
        sign = old.reshape(len(old), 128, 2, 128, 2).mean(axis=(2, 4)) >= 127.5
        top = level >= 128
    else:
        base, logit, _half, low = new
        if method == "joint":
            level = base
            sign = low >= 0
            top = logit >= 0
        elif method == "blend":
            level = np.rint(base * 0.65 + old * 0.35).astype(np.uint8)
            fine = old.reshape(len(old), 128, 2, 128, 2).mean(axis=(2, 4))
            sign = low + (fine - 127.5) / 12.0 >= 0
            top = logit + (old.astype(np.float32) - 127.5) / 16.0 >= 0
        else:
            raise ValueError("unknown raster treatment")
    native = np.where(top, np.maximum(level, 128), np.minimum(level, 127))
    small = x if m == "ft128" else np.where(sign, np.uint8(255), np.uint8(0))
    return level, native, small


def proposals(root, m, src, methods):
    if (
        not set(methods) <= set(METHODS)
        or not len(src)
        or src.shape[1:] != (FORMATS[m][0],) * 2
        or src.dtype != np.uint8
    ):
        raise ValueError("bad restoration request")
    if "previous" in methods:
        yield "previous", previous(root, src, m), 2048
    rest = [k for k in methods if k != "previous"]
    if not rest:
        return
    estimate = raster_net.load(root)
    predictors = {s: raster_low.load(root, s) for s in raster_low.LEVELS}
    _, edge = load_edge(root / "edge8-wide.npz")
    prepared = {k: {"side": 2048, "paths": []} for k in rest}
    for j in range(0, len(src), 96):
        x = src[j : j + 96]
        old = enhance(root, m, x)
        new = raster_net.predict(estimate, x, m)
        for method in rest:
            raw, high, half = high_signs(m, x, old, new, method)
            goals = {
                s: binarize(raster_low.forecast(net, x, raw, m, s))
                for s, net in predictors.items()
            }
            goals.update({256: high, 128: half})
            paths = extract(raw, edge, 1, variants=VARIANTS[:3], workers=3)
            batch, moves = fit_signs(paths, 2048, goals)
            result, _ = correct(batch, goals, moves)
            prepared[method]["paths"].extend(result["paths"])
    for method in rest:
        yield method, prepared[method], GRID


def project(root, src, mode):
    selected = frozen(root, mode)
    _, batch, grid = next(proposals(root, mode, src, [selected["winner"]]))
    if grid != selected["grid"]:
        raise ValueError("unknown grid")
    return batch, grid


def select(root, m):
    base = root / "bridge" / m
    cfg = fingerprint(root, m)
    scores = {}
    for method in METHODS:
        score, errors, iou = 0, 0, 0.0
        for part in COHORTS:
            results = read(base / part / f"{method}.json")
            if results["config"] != cfg:
                raise ValueError("changed restoration under evaluation")
            sizes = results["sizes"].values()
            score += results["passed"] - 3 * sum(
                v["lost"] + v["overflow"] for v in sizes
            )
            errors += sum(v["changed"] for v in sizes)
            iou += results["sizes"]["256"]["iou"]
        scores[method] = [score, -errors, iou]
    winner = max(scores, key=scores.get)
    plan = {
        "winner": winner,
        "grid": 2048 if winner == "previous" else GRID,
        "config": cfg,
        "scores": scores,
    }
    dest = base / "selection.json"
    if dest.exists() and read(dest) != plan:
        raise ValueError("restoration already selected")
    save_json(dest, plan)
    print(m, winner, scores, flush=True)


def audit(root, part, m):
    start = monotonic()
    cfg = fingerprint(root, m)
    chosen = None if part in COHORTS else frozen(root, m)["winner"]
    methods = METHODS if not chosen else list(dict.fromkeys(["previous", chosen]))
    folder = root / "bridge" / m / part
    folder.mkdir(parents=True, exist_ok=True)
    rows, src, teacher, ordering = data(root, part, m)
    generated = list(proposals(root, m, src, methods))
    refs = {s: teacher.images(s) for s in SIZES}
    results = {}
    for method, batch, grid in generated:
        masks, size, over = evaluate(batch, grid)
        result = issue_counts(compare(refs, masks, over, teacher.ids))
        result.update(bytes=size, config=cfg, grid=grid, ordering=ordering)
        if method == "previous" and part in ("validation", "gj"):
            prev = root / "enhanced" / m
            key = read(prev / "selection.json")["winner"]
            prior = read(prev / part / f"{key}.json")
            if any(
                prev_row[str(s)] != new_row[str(s)]
                for prev_row, new_row in zip(prior["rows"], result["rows"], strict=True)
                for s in SIZES
            ):
                raise ValueError("previous renderer changed")
        results[method] = result
        save_json(folder / f"{method}.json", result)
        if chosen:
            for s, images in masks.items():
                images.tofile(folder / f"{method}-{s}.raw")
            if method == chosen:
                with gzip.open(
                    folder / "selected.json.gz", "wt", compresslevel=1
                ) as handle:
                    json.dump(batch, handle)
        print(
            part,
            m,
            method,
            result["passed"],
            [v["changed"] for v in result["sizes"].values()],
            [v["lost"] for v in result["sizes"].values()],
            round(result["sizes"]["256"]["iou"], 6),
            round(monotonic() - start, 1),
            flush=True,
        )
    if chosen:
        save_json(
            folder / "summary.json", assemble(rows, results, ["previous"], chosen)
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=[*COHORTS, *HOLDOUT, "select"])
    p.add_argument("modes", nargs="+", choices=MODES)
    a = p.parse_args()
    torch.set_num_threads(1)
    for m in a.modes:
        if a.part == "select":
            select(a.root, m)
        else:
            audit(a.root, a.part, m)
