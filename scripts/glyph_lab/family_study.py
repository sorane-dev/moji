"""Compile and verify a cross-fitted GJ family against locked comparators.

The Gothic condition and the numeric masters are synthetic Bunsen presets.
Each predicted glyph uses the paired estimators of one held-out fold.
"""

import argparse
import gzip
import json
import tempfile
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import assemble, read
from family_data import EVAL, FOLDS, STYLE, label, open_family, partition
from family_net import SIDES, load, path_for
from master_fine import predict, spurious
from master_study import GRID, loss_audit
from metrics import save_json
from outline import compile_otf
from prepare import digest
from proof import verify
from quality import SIZES, compare

METHOD = "adapted"


def previous(root, w):
    base = root / "style" if w == STYLE else root / "master/refined"
    directory = base / "gj"
    if w != STYLE:
        directory = directory / str(w)
    return directory, read(base / "selection.json")["winner"]


def predict_fold(root, source, coarse, doc, fold, w):
    _, _, test = partition(doc, fold)
    pair = load(root, fold, 256), {s: load(root, fold, s) for s in (24, 48)}
    batch, raw = predict({"second": pair}, source[test], coarse[test], w, ["refined"])[
        "refined"
    ]
    if batch["side"] != 512 or len(batch["paths"]) != len(test):
        raise ValueError("incomplete fold")
    return test, batch["paths"], raw


def collect(root, source, coarse, doc, w):
    paths = [None] * len(source)
    images = np.empty_like(source)
    started = monotonic()
    for k in range(FOLDS):
        test, subset, raw = predict_fold(root, source, coarse, doc, k, w)
        if any(paths[i] is not None for i in test):
            raise ValueError("duplicate holdout")
        for i, path in zip(test, subset, strict=True):
            paths[i] = path
        images[test] = raw
        print(label(w), k, len(test), round(monotonic() - started, 2), flush=True)
    if not all(paths):
        raise ValueError("unpredicted glyph")
    return {"paths": paths, "side": 512}, images


def evaluate(root, rows, truth, overflow, w, batch, raw):
    ids = [r["id"] for r in rows]
    folder = root / f"family/{label(w)}"
    folder.mkdir(exist_ok=True)
    baseline, name = previous(root, w)
    old = read(baseline / f"{name}.json")
    if [r["id"] for r in old["rows"]] != ids:
        raise ValueError("different baseline population")
    for s in SIZES:
        old_clips = old["reference_overflow"].get(str(s), [])
        if sorted(old_clips) != sorted(i + 1 for i in overflow[s]):
            raise ValueError(f"reference overflow differs at {s}")
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        font = Path(temp) / "preview.otf"
        tiles, length, over = compile_otf(
            batch,
            SIZES,
            font_output=font,
            font_args=["--upem", str(GRID), "--no-simplify"],
        )
        verify(font, len(ids), tiles, expected_overflow=over)
        out = folder / font.name
        font.replace(out)
    entry = compare(truth, tiles, over, ids)
    raw.tofile(folder / "estimate.raw")
    outlines = folder / "paths.json.gz"
    outlines.write_bytes(gzip.compress(json.dumps(batch).encode(), mtime=0))
    files = {}
    for s, x in tiles.items():
        p = folder / f"{METHOD}-{s}.raw"
        x.tofile(p)
        files[p.name] = digest(p)
    entry.update(
        bytes=length,
        grid=GRID,
        family=label(w),
        font=digest(out),
        estimate=digest(folder / "estimate.raw"),
        paths=digest(outlines),
        files=files,
        data=digest(root / "family/data.json"),
        models=[
            {str(s): digest(path_for(root, f, s).with_suffix(".json")) for s in SIDES}
            for f in range(FOLDS)
        ],
        lost=loss_audit(truth, tiles, entry),
        spurious=spurious(truth, tiles),
        reference_overflow={str(s): [i + 1 for i in overflow[s]] for s in SIZES},
    )
    save_json(folder / f"{METHOD}.json", entry)
    summary = assemble(rows, {name: old, METHOD: entry}, [name], METHOD)
    summary["baseline"] = name
    summary["reference_is_synthetic"] = True
    save_json(folder / "summary.json", summary)
    print(
        label(w),
        summary["paired"][name]["all"]["strict"],
        round(entry["sizes"]["128"]["iou"], 6),
        [x["lost"] for x in entry["sizes"].values()],
        list(entry["spurious"].values()),
        flush=True,
    )


def audit(root, weights):
    rows, source, guides, answers, overflow, doc = open_family(root)
    for w in weights:
        batch, raw = collect(root, source, guides[w], doc, w)
        evaluate(root, rows, answers[w], overflow[w], w, batch, raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--weights", choices=EVAL, type=int, nargs="+", default=(STYLE, 300, 550, 700)
    )
    a = parser.parse_args()
    torch.set_num_threads(1)
    audit(a.root, a.weights)
