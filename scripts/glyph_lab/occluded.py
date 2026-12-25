"""Delete the identical rendered stroke after layout and check for shortcuts.

KAGE deletion may re-space other strokes. A second challenge reproduces the
layout of the intact glyph and hides only the selected stroke immediately
before the same overlap removal and CFF conversion. Reference registration is
always recomputed with the observed (possibly defective) image.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from damage_data import register
from dense_fit import BINARY
from fault_net import AREA, labels
from infill_study import PRIMARY, context
from ink_audit import cache_read, forecasts, local, strategies
from ink_locator import load
from metrics import save_json
from omission_audit import infer, metrics
from omission_data import FOLDS, indices
from omission_net import BUDGETS, threshold
from outline import compile_otf
from pen_oracle import programs
from prepare import digest

ARMS = ("omitted", "repeat")
CHUNK = 144


def config(root):
    return {
        "compiler": digest(BINARY),
        "folds": digest(root / "omission/data.json"),
        "deletions": digest(root / "fault/omissions/dataset.json"),
        "arms": list(ARMS),
        "visibility": AREA,
    }


def build(root):
    import cv2

    cv2.setNumThreads(1)
    started = monotonic()
    rows, data, keep, doc = context(root)
    programs_by_arm, deps = programs(root, rows, doc)
    orig = programs_by_arm["current"]
    n = len(orig)
    cuts = {
        "current": [None] * n,
        "omitted": read(root / "fault/omissions/dataset.json")["stroke"],
        "repeat": doc["indices"][0],
    }
    dest = root / "occluded"
    dest.mkdir(exist_ok=True)
    recorded = {}
    clean = data["current"][0]
    for key, cut in cuts.items():
        tiles = np.empty_like(clean)
        valid = keep["current"].copy()
        for j in range(0, n, CHUNK):
            sl = slice(j, j + CHUNK)
            out, _, clips = compile_otf(
                {"glyphs": orig[sl], "dependencies": deps, "omit": cut[sl]},
                (128,),
                binary=BINARY,
            )
            valid[np.asarray(clips[128], int) + j - 1] = False
            tiles[sl] = out[128]
        if key == "current":
            if not np.array_equal(clean, tiles):
                raise ValueError("incompatible occlusion renderer")
            print("controls", n, round(monotonic() - started, 1), flush=True)
            continue
        partner = register(tiles, data["current"][1])
        a = labels(clean, tiles)
        visible = a[:, 0].sum((1, 2)) >= AREA
        changes = {}
        for method, x in (("before", data[key][0]), ("after", tiles)):
            diff = clean.astype(np.int16) - x
            mass = np.abs(diff).sum((1, 2))
            added = np.maximum(-diff, 0).sum((1, 2))
            changes[method] = {
                "added_fraction": float(added.sum() / mass.sum()),
                "affected": int((added > 255).sum()),
                "mean_pixels": float(mass.mean() / 255),
            }
        p = dest / f"{key}.npz"
        np.savez_compressed(
            p, observed=tiles, registered=partner, keep=valid & visible & keep[key]
        )
        recorded[key] = {
            "data": digest(p),
            "common": int((valid & visible & keep[key]).sum()),
            "mass": changes,
        }
        print(key, recorded[key], round(monotonic() - started, 1), flush=True)
    save_json(
        dest / "data.json",
        {"config": config(root), "cv": cv2.__version__, "sets": recorded},
    )


def read_challenge(root, inputs, key):
    if key not in ARMS:
        raise ValueError("unknown challenge")
    p = root / "occluded" / f"{key}.npz"
    meta = read(p.parent / "data.json")
    if meta["config"] != config(root) or meta["sets"][key]["data"] != digest(p):
        raise ValueError("changed occlusion examples")
    with np.load(p, allow_pickle=False) as data:
        return (data["observed"], inputs["current"][1], data["registered"]), data[
            "keep"
        ]


def assess(root, method):
    start = monotonic()
    rows, data, keep, doc = context(root)
    n = len(rows)
    original = data["current"]
    masks = {k: read_challenge(root, data, k) for k in ARMS}
    cases = {
        "clean": original,
        **{k: data[k] for k in ARMS},
        **{k + "_fixed": v[0] for k, v in masks.items()},
    }
    cuts = {str(r): np.empty(n, np.float32) for r in BUDGETS}
    outputs = {}
    for fold in range(FOLDS):
        _, val, test = indices(doc, fold)
        tiles = tuple(
            np.concatenate(
                [
                    x[val] if i == 0 else x[test]
                    for i, x in enumerate(
                        [original[k], *(c[k] for c in cases.values())]
                    )
                ]
            )
            for k in range(3)
        )
        if method == "ink":
            ids, _, _, plan = cache_read(root, doc, fold)
            if not np.array_equal(ids, test):
                raise ValueError("fold mismatch")
            net, _ = load(root, fold)
            raw, pred = forecasts(net, tiles)
            raw["prior"] = infer(root, "paired", fold)(tiles)
            raw["local"] = local(tiles[0], pred["shifted"])
            h = strategies(raw, len(val))[plan["locator"]]
        else:
            h = infer(root, method, fold)(tiles)
        from fault_net import peak

        for r in BUDGETS:
            cut = threshold(peak(h[: len(val)]), r)
            cuts[str(r)][test] = cut
            if (
                method == "ink"
                and abs(
                    cut - plan["calibration"][PRIMARY]["rates"][str(r)]["threshold"]
                )
                > 1e-4
            ):
                raise ValueError("detector calibration mismatch")
        for k, v in zip(cases, np.split(h[len(val) :], len(cases)), strict=True):
            if k not in outputs:
                outputs[k] = np.empty((n, *v.shape[1:]), np.float32)
            outputs[k][test] = v
        print(method, fold, round(monotonic() - start, 1), flush=True)
    measured = {}
    for key, tiles in cases.items():
        if key == "clean":
            continue
        a = labels(original[0], tiles[0])
        # Only a detected ink deficit at the matching site counts.
        a[:, 1] = 0
        use = masks[key.removesuffix("_fixed")][1]
        measured[key] = {
            k: metrics(
                outputs["clean"],
                outputs[key],
                a,
                use,
                keep["current"],
                np.ones(n, bool),
                cut,
            )
            for k, cut in cuts.items()
        }
        print(key, measured[key]["0.01"], flush=True)
    base = root / "occluded"
    np.savez_compressed(base / f"{method}.npz", **outputs, **cuts)
    save_json(
        base / f"{method}.json",
        {
            "input": digest(base / "data.json"),
            "heatmaps": digest(base / f"{method}.npz"),
            "method": method,
            "results": measured,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("task", choices=("build", "paired", "blind", "ink"))
    args = parser.parse_args()
    torch.set_num_threads(1)
    if args.task == "build":
        build(args.root)
    else:
        assess(args.root, args.task)
