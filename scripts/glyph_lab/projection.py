"""Select a single outline per glyph using the 256px input alone."""

import argparse
import json
from pathlib import Path

import numpy as np
from contours import (
    FONT_ARGS,
    VARIANTS,
    combine,
    emit,
    extract,
    load_edge,
    rows_for,
    traced,
)
from fidelity import Master
from metrics import save_json
from outline import compile_otf
from prepare import digest
from quality import SIZES, metrics
from raster_proxy import area, estimate

WEIGHTS = (0.0, 0.25, 0.5, 0.75, 1.0)


def penalties(proxy, tiles):
    """Match regions and holes. A lost ink island outweighs all four shape tests."""

    def cost(a, b):
        report = metrics(a, b)
        return report["changed"] + 4 * report["lost"]

    return np.array(
        [[cost(a, b) for a, b in zip(proxy, tile, strict=True)] for tile in tiles],
        dtype=np.int16,
    )


def projections(inputs, paths, side, root, weights):
    # References to the original font and its other renders are intentionally
    # absent from this interface. Ties prefer the first high-fidelity trace.
    candidates = []
    outside = []
    for strings in paths:
        output, _, over = compile_otf(
            {"side": side, "paths": strings}, SIZES, font_args=FONT_ARGS
        )
        candidates.append(output)
        outside.append({g - 1 for group in over.values() for g in group})
    costs = np.zeros((len(weights), len(paths), len(inputs)), dtype=np.int16)
    for i, out in enumerate(outside):
        costs[:, i, list(out)] += 32
    for s in (256, 128):
        costs += penalties(area(inputs, s), [t[s] for t in candidates])
    for s in (24, 48):
        proxy = estimate(inputs, s, root / f"proxy{s}.npz")
        tiles = [t[s] for t in candidates]
        avg = np.mean(tiles, axis=0, dtype=np.float32)
        for j, w in enumerate(weights):
            target = np.rint((1 - w) * avg + w * proxy).astype(np.uint8)
            costs[j] += penalties(target, tiles)
    return np.argmin(costs, axis=1), np.min(costs, axis=1)


def recipe(root, model):
    files = [model, root / "proxy24.npz", root / "proxy48.npz"]
    training = digest(root / "train/manifest.json")
    for file in files:
        meta = json.loads(file.with_suffix(".json").read_text())
        if (
            digest(file) != meta["sha256"]
            or meta.get("train", meta.get("training")) != training
        ):
            raise ValueError("model from a different corpus")
    return {
        "model": model.name,
        "checkpoints": {f.name: digest(f) for f in files},
        "variants": [list(v) for v in VARIANTS],
        "font_args": FONT_ARGS,
        "training": training,
        "validation": digest(root / "validation/manifest.json"),
    }


def review(root, part, model):
    out = root / "projection"
    plan = out / "selection.json"
    if part == "validation":
        config = recipe(root, model)
        weights = WEIGHTS
    else:
        chosen = json.loads(plan.read_text())
        config = chosen["config"]
        model = root / config["model"]
        if recipe(root, model) != config:
            raise ValueError("model or evaluation inputs changed")
        weights = [chosen["weight"]]
    rows, font, signature = rows_for(root, part)
    master = Master(font, rows)
    raw = master.images(256)
    cache = root / "contours" / part / f"{model.stem}-r1.json.gz"
    paths, meta = traced(cache, raw, model, 1, signature)
    print(part, "vectorized", len(rows), flush=True)
    choices, costs = projections(raw, paths, meta["side"], root, weights)
    # Generate all choices *before* loading the other reference sizes.
    targets = {s: master.images(s) for s in SIZES}
    folder = out / part
    folder.mkdir(parents=True, exist_ok=True)
    trials = []
    for w, cost, idx in zip(weights, costs, choices, strict=True):
        name = f"w{round(100 * w):03}" if part == "validation" else "chosen"
        output, nbytes, over = combine(paths, idx, meta["side"])
        result = emit(
            folder / f"{name}.json",
            master.ids,
            targets,
            output,
            over,
            nbytes,
            weight=w,
            choices=idx.tolist(),
            cost=cost.tolist(),
            metadata=meta,
        )
        for s, tiles in output.items():
            if part != "validation":
                tiles.tofile(folder / f"{name}-{s}.raw")
        trials.append(
            {
                "weight": w,
                "pass": result["passed"],
                "counts_ok": result["counts_ok"],
                "lost": sum(m["lost"] for m in result["sizes"].values()),
                "iou": result["sizes"]["128"]["iou"],
            }
        )
    unselected = np.zeros(len(rows), int)
    output, nbytes, over = combine(paths, unselected, meta["side"])
    emit(
        folder / "single.json",
        master.ids,
        targets,
        output,
        over,
        nbytes,
        metadata=meta,
        variant=0,
    )
    if part == "validation":
        winner = max(
            trials, key=lambda v: (v["pass"] - v["lost"], v["counts_ok"], v["iou"])
        )
        save_json(
            plan, {"config": config, "weight": winner["weight"], "trials": trials}
        )
    return trials


def project(root, inputs):
    if inputs.ndim != 3 or inputs.shape[1:] != (256, 256) or inputs.dtype != np.uint8:
        raise ValueError("expected a batch of 256px 8-bit ink masks")
    plan = json.loads((root / "projection/selection.json").read_text())
    spec = plan["config"]
    for f, expected in spec["checkpoints"].items():
        if digest(root / f) != expected:
            raise ValueError("changed model")
    if spec["font_args"] != FONT_ARGS or spec["variants"] != [
        list(v) for v in VARIANTS
    ]:
        raise ValueError("trace parameters changed")
    meta, params = load_edge(root / spec["model"])
    side = 256 * meta["factor"]
    paths = extract(inputs, params, 1)
    indices, costs = projections(inputs, paths, side, root, [plan["weight"]])
    return {
        "side": side,
        "paths": [paths[j][i] for i, j in enumerate(indices[0])],
    }, costs[0]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=["validation", "test", "gj"])
    p.add_argument("--model", default="edge8-wide.npz")
    args = p.parse_args()
    review(args.root, args.part, args.root / args.model)
