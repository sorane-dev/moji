"""Re-create both image-only candidates inside a fold, for paired calibration.

Validation predictions must use the outer fold's model, not another model
that has seen test letters. The held-out 550 is never used for calibration.
"""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from detail_eval import calibrate, from_masks
from family_data import EVAL, FOLDS, SELECT, STYLE, label, open_family, partition
from family_net import SIDES, load, path_for
from family_study import previous
from master_fine import load_models, predict
from master_study import GRID, trace_all
from metrics import save_json
from outline import compile_otf
from prepare import digest
from quality import SIZES

NAME = "paired-family"


def outputs(root, w, k):
    return root / NAME / label(w) / ("base" if k is None else f"val-{k}")


def contract(root, w, k):
    base, name = previous(root, w)
    return {
        "data": digest(root / "family/data.json"),
        "weight": w,
        "fold": k,
        "original": digest(base / f"{name}.json"),
        "grid": GRID,
        "estimators": {}
        if k is None
        else {str(s): digest(path_for(root, k, s).with_suffix(".json")) for s in SIDES},
    }


def store(root, w, k, idx, paths, raw, args):
    folder = outputs(root, w, k)
    folder.mkdir(parents=True, exist_ok=True)
    font = folder / "preview.otf"
    images, _, over = compile_otf(paths, SIZES, font_output=font, font_args=args)
    if k is None:
        base, name = previous(root, w)
        for s in SIZES:
            if (
                digest(base / f"{name}-{s}.raw")
                != hashlib.sha256(images[s]).hexdigest()
            ):
                raise ValueError(f"could not reproduce the original {s}px views")
    p = folder / "paths.json.gz"
    with gzip.open(p, "wt", compresslevel=1) as f:
        json.dump(paths, f, allow_nan=False)
    files = {}
    for s, x in [("estimate", raw), *list(images.items())]:
        q = folder / f"{s}.raw"
        x.tofile(q)
        files[q.name] = digest(q)
    save_json(
        folder / "meta.json",
        {
            "config": contract(root, w, k),
            "files": files,
            "ids": idx.tolist(),
            "over": {str(s): v for s, v in over.items()},
            "font": digest(font),
            "paths": digest(p),
            "args": args,
        },
    )


def cached(root, w, k, idx):
    folder = outputs(root, w, k)
    report = read(folder / "meta.json")
    if (
        report["config"] != contract(root, w, k)
        or report["ids"] != idx.tolist()
        or report["font"] != digest(folder / "preview.otf")
        or report["paths"] != digest(folder / "paths.json.gz")
        or any(digest(folder / q) != v for q, v in report["files"].items())
    ):
        raise ValueError("invalid family candidate")
    tiles = {
        s: np.memmap(folder / f"{s}.raw", np.uint8, "r", shape=(len(idx), s, s))
        for s in SIZES
    }
    raw = np.memmap(folder / "estimate.raw", np.uint8, "r", shape=(len(idx), 256, 256))
    outside = {int(k): v for k, v in report["over"].items()}
    return tiles, raw, outside


def original(root, w, source, guide):
    base, name = previous(root, w)
    if w == STYLE:
        spec = read(base / f"{name}.json")["spec"]
        raw = calibrate(from_masks(spec, source), spec["tuning"])
        paths = trace_all(raw, 2)
        return paths, raw, spec["font_args"]
    if name != "refined":
        raise ValueError("unknown original")
    paths, raw = predict(load_models(root, [name]), source, guide, w, [name])[name]
    return paths, raw, ["--upem", str(GRID), "--no-simplify"]


def build(root, weights, base=False):
    started = monotonic()
    _, src, guides, _, _, doc = open_family(root)
    for w in weights:
        if not base and w not in SELECT:
            raise ValueError("unseen condition cannot enter calibration")
        for k in [None] if base else range(FOLDS):
            idx = np.arange(len(src)) if base else partition(doc, k)[1]
            p = outputs(root, w, k)
            if not (p / "meta.json").exists():
                if base:
                    paths, raw, args = original(root, w, src, guides[w])
                else:
                    pair = (
                        load(root, k, 256),
                        {s: load(root, k, s) for s in SIDES if s != 256},
                    )
                    paths, raw = predict(
                        {"second": pair}, src[idx], guides[w][idx], w, ["refined"]
                    )["refined"]
                    args = ["--upem", str(GRID), "--no-simplify"]
                store(root, w, k, idx, paths, raw, args)
            cached(root, w, k, idx)
            print(w, k, len(idx), round(monotonic() - started, 1), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("weights", nargs="+", type=int, choices=EVAL)
    p.add_argument("--base", action="store_true")
    a = p.parse_args()
    torch.set_num_threads(1)
    build(a.root, a.weights, a.base)
