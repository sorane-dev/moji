"""Fit alternative MJ masks and prepare fresh, point-matched weight predictions."""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph

if __package__:
    from . import gothic_priors as priors
    from .gothic_data import ROOT, digest, save
    from .gothic_fit import Result, candidate, compile_face, edge, trial_font
    from .gothic_quality import render
    from .gothic_regular import validate
    from .gothic_sources import Sources
    from .gothic_trials import read
    from .rebuild_gothic import fit_key, load_fits, save_fits
else:
    import gothic_priors as priors
    from gothic_data import ROOT, digest, save
    from gothic_fit import Result, candidate, compile_face, edge, trial_font
    from gothic_quality import render
    from gothic_regular import validate
    from gothic_sources import Sources
    from gothic_trials import read
    from rebuild_gothic import fit_key, load_fits, save_fits


def fit_one(job):
    cv2.setNumThreads(1)
    src, raw = job
    if edge(cv2.GaussianBlur(raw, (0, 0), 0.75)):
        return Result(params={"skip": "border"}), None
    result = candidate(src, raw)
    if result.glyph is None or result.params.get("image") != "standard":
        return Result(params={"skip": "fit"}), None
    problem = validate(src, render(compile_face([result.glyph]), 1))
    if problem:
        return Result(params={"skip": problem}), None
    return result, priors.features(src)


def version(args):
    return {
        "fit": fit_key(args),
        "trials": digest(args.predictions / "predictions.json"),
        "priors": digest(args.priors),
        "style": priors.version(args.data),
        "program": digest(Path(__file__)),
    }


def unpack(records):
    for gid, blob, mask, log in records:
        if not log["passed"]:
            continue
        target = np.asarray(log["params"]["expect"])
        if (
            target.shape != (len(priors.FIELDS),)
            or not np.isfinite(target).all()
            or not mask.any()
        ):
            raise ValueError(f"Invalid trial fit for {gid}")
        g = Glyph(blob)
        g.expand(None)
        if g.numberOfContours < 1:
            raise ValueError(f"Invalid fitted glyph for {gid}")
        yield gid, g


def key(meta, name):
    return json.dumps([meta, name], sort_keys=True)


def build(args):
    start = time.monotonic()
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = args.out / "regular.json"
    if manifest.exists():
        raise ValueError("Use a new trial directory")
    src = Sources(args.proto)
    meta = version(args)
    model = priors.restore(args.data, args.priors)
    shapes = {}
    batches = []
    counts = Counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for chunk, values in read(args.predictions, src):
            p = args.out / "fits" / chunk.path.name
            k = key(meta, p.name)
            if not p.exists():
                data = zip(values["src"], values["pred"], strict=True)
                items = list(pool.map(fit_one, data, chunksize=8))
                accepted = [(r, x) for r, x in items if x is not None]
                if accepted:
                    expected = model.predict(np.stack([x for _, x in accepted]))
                    for (r, _), y in zip(accepted, expected, strict=True):
                        r.params["expect"] = y.round(7).tolist()
                save_fits(p, k, chunk.gids, [r for r, _ in items])
            rows = load_fits(p, k, chunk.gids)
            shapes.update(unpack(rows))
            counts.update(r["params"].get("skip", "accepted") for _, _, _, r in rows)
            batches.append({"file": p.name, "hash": digest(p), "gids": chunk.gids})
            print(p.name, len(shapes), round(time.monotonic() - start, 1), flush=True)
    if not shapes or meta != version(args) or counts["accepted"] != len(shapes):
        raise ValueError("Empty trial or inconsistent inputs")
    tt = trial_font(shapes.values())
    with TTFont(src.mj, lazy=True) as ref:
        tt["head"].created = tt["head"].modified = ref["head"].modified
    tt.recalcTimestamp = False
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        path = Path(tmp) / "Regular.ttf"
        tt.save(path)
        info = {
            "version": meta,
            "batches": batches,
            "font": digest(path),
            "fields": priors.FIELDS,
            "counts": counts,
            "gids": list(shapes),
        }
        report = Path(tmp) / "regular.json"
        save(report, info)
        path.replace(args.out / path.name)
        report.replace(manifest)
    print("trials", dict(counts), flush=True)


def verify(folder):
    info = json.loads((folder / "regular.json").read_text())
    ids = info["gids"]
    if (
        not ids
        or len(ids) != len(set(ids))
        or info["font"] != digest(folder / "Regular.ttf")
        or tuple(info["fields"]) != priors.FIELDS
    ):
        raise ValueError("Invalid trial font or index")
    return info


def records(folder, info):
    order = iter(info["gids"])
    for b in info["batches"]:
        name = b["file"]
        path = folder / "fits" / name
        if Path(name).name != name or digest(path) != b["hash"]:
            raise ValueError("Different fitted trials")
        for gid, _blob, mask, r in load_fits(
            path, key(info["version"], name), b["gids"]
        ):
            if r["passed"]:
                if next(order, None) != gid:
                    raise ValueError("Different trial order")
                yield gid, mask, np.asarray(r["params"]["expect"])
    if next(order, None) is not None:
        raise ValueError("Incomplete trials")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--predictions", type=Path, required=True)
    p.add_argument("--priors", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if args.workers < 1:
        p.error("Use positive workers")
    cv2.setNumThreads(1)
    build(args)


if __name__ == "__main__":
    main()
