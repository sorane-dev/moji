"""Recover missing members of the GJ family using the frozen 13-image recipe.

Keep the accepted subset unchanged. Inputs to the estimator are masks, never
the TrueType outline. A failure in one tile is retried outside its batch.
"""

import argparse
import gzip
import json
import traceback
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from detail_study import infer
from fit_fonts import AC_SHA
from fontTools.ttLib import TTFont
from outline import set_origin
from panels_fit import SIZES
from prepare import digest, render


def acquire(face, subset):
    obs = {}
    for side in SIZES:
        set_origin(face, side)
        obs[side] = np.stack([render(face, entry[1], side) for entry in subset])
    return obs


def recover(root, face, subset):
    try:
        images = acquire(face, subset)
        result, changes = infer(root, images, vertices=True)
        if result["side"] != 2048:
            raise ValueError("unexpected coordinate grid")
        for (name, gid), path in zip(subset, result["paths"], strict=True):
            if not path:
                raise ValueError("no path")
            yield dict(id=name, gid=gid, path=path)
    except Exception as error:
        if len(subset) > 1:
            print("retry", len(subset), repr(error), flush=True)
            k = len(subset) // 2
            for section in (subset[:k], subset[k:]):
                yield from recover(root, face, section)
        else:
            traceback.print_exc()
            name, gid = subset[0]
            yield dict(id=name, gid=gid, error=repr(error))


def run(root, font, folder, lane, lanes, width, stop):
    import torch

    torch.set_num_threads(1)
    if digest(font) != AC_SHA:
        raise ValueError("unexpected source")
    bundle = root / "runtime-vertex"
    approved = json.loads((root / "gj/manifest.json").read_text())["rows"]
    done = {x["id"] for x in approved}
    with TTFont(font, lazy=True) as f:
        names = {v: f.getGlyphID(v) for k, v in f.getBestCmap().items() if k >= 0x100000}
    if len(names) != 9420 or len(done) != 2709 or not done < set(names):
        raise ValueError("bad repertoire")
    todo = sorted((k, g) for k, g in names.items() if k not in done)
    face = ft.Face(str(font))
    folder.mkdir(parents=True, exist_ok=True)
    start = monotonic()
    tag = dict(
        source=AC_SHA, recipe=digest(bundle / "bundle.json"), width=width, side=2048, sizes=list(SIZES)
    )
    count = bad = 0
    for i in range(lane * width, len(todo), width * lanes):
        if stop and i >= stop:
            break
        subset = todo[i : i + width]
        file = folder / f"slice-{i:05}.json.gz"
        if file.exists():
            doc = json.loads(gzip.decompress(file.read_bytes()))
            if doc["source"] != tag:
                raise ValueError("stale results")
        else:
            print("begin", i, subset[0], len(subset), flush=True)
            rows = list(recover(bundle, face, subset))
            doc = dict(source=tag, rows=rows)
            if not any("path" in x for x in rows):
                raise ValueError("batch failed")
            tmp = file.with_suffix(".tmp")
            tmp.write_bytes(
                gzip.compress(json.dumps(doc, separators=(",", ":")).encode(), compresslevel=3, mtime=0)
            )
            tmp.replace(file)
        if [(x["id"], x["gid"]) for x in doc["rows"]] != subset:
            raise ValueError("wrong slice")
        count += len(subset)
        bad += sum("error" in x for x in doc["rows"])
        print("complete", lane, i, count, "bad", bad, "time", round(monotonic() - start, 2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("root", "font", "folder"):
        p.add_argument(key, type=Path)
    p.add_argument("--lane", type=int, default=0)
    p.add_argument("--lanes", type=int, default=1)
    p.add_argument("--width", type=int, default=48)
    p.add_argument("--stop", type=int)
    a = p.parse_args()
    if not 0 <= a.lane < a.lanes or a.width < 1:
        p.error("invalid lane or batch width")
    run(**vars(a))
