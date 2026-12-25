"""Blind outline selection with a coverage-consistency check.

Only the input grayscale tile is available to the selector. References at
other sizes may be used for supervised training or for reporting, never as
features for held-out glyphs.
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from fidelity import Master
from highres import ACGJM, IPAMJ
from metrics import save_json
from outline import compile_otf, trace
from prepare import digest
from quality import SIZES, compare
from subpixel import predict

# Alphamax and black level. Keep the same magnification and curve tolerance.
VARIANTS = [(0.3, 0.5), (0.1, 0.5), (0.6, 0.5), (0.3, 0.44), (0.3, 0.56), (1.0, 0.5)]
FONT_ARGS = ["--upem", "2048", "--no-simplify"]


def load_edge(model):
    meta = json.loads(model.with_suffix(".json").read_text())
    if digest(model) != meta["sha256"]:
        raise ValueError("changed edge model")
    with np.load(model, allow_pickle=False) as a:
        params = dict(a)
    if (
        meta["factor"] ** 2 != params["W2"].shape[1]
        or meta["width"] ** 2 != params["W0"].shape[0]
    ):
        raise ValueError("edge model metadata mismatch")
    return meta, params


def extract(inputs, params, steps, variants=VARIANTS, workers=6):
    # Predict each high-resolution mask once. Do not allocate N * 2048**2.
    def one(image):
        high = predict(image, params, steps)
        return [
            trace(high, 1, ("-k", str(k), "-a", str(alpha), "-O", "0.15"))
            for alpha, k in variants
        ]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        paths = list(pool.map(one, inputs))
    return list(zip(*paths, strict=True))


def rows_for(root, part, limit=None):
    data = root / part / "manifest.json"
    meta = json.loads(data.read_text())
    rows = meta["rows"][:limit]
    font = (
        ACGJM
        if part
        in (
            "gj",
            "other_gj",
            "scale_gj",
            "fresh_gj",
            "cal_gj",
            "view_gj",
            "integral_gj",
        )
        else IPAMJ
    )
    if digest(font) != meta["sources"][str(font)]:
        raise ValueError("changed reference file")
    return rows, font, digest(data)


def traced(path, raw, model, steps, signature, variants=VARIANTS, *, workers=6):
    """A cache never contains targets or measurements."""
    import gzip

    meta, params = load_edge(model)
    side = raw.shape[1] * meta["factor"]
    if meta["side"] != raw.shape[1]:
        raise ValueError("incorrect source size")
    info = {
        "steps": steps,
        "sha256": meta["sha256"],
        "signature": signature,
        "variants": list(map(list, variants)),
        "side": side,
        "n": len(raw),
    }
    if path.is_file():
        with gzip.open(path, "rt") as f:
            z = json.load(f)
        if info != z["metadata"]:
            raise ValueError(f"stale cache {path}")
        paths = z["paths"]
    else:
        paths = extract(raw, params, steps, variants, workers)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with gzip.open(tmp, "wt", compresslevel=1) as f:
            json.dump({"metadata": info, "paths": paths}, f)
        tmp.replace(path)
    if len(paths) != len(variants) or not all(len(row) == len(raw) for row in paths):
        raise ValueError("incomplete trace cache")
    return paths, info


def issue_counts(result):
    for row in result["rows"]:
        row["counts_ok"] = all(
            not any(row[str(s)][k] for k in ("lost", "topology", "overflow"))
            for s in SIZES
        )
    result["counts_ok"] = sum(r["counts_ok"] for r in result["rows"])
    return result


def emit(path, ids, refs, output, overflow, nbytes, **opts):
    result = issue_counts(compare(refs, output, overflow, ids))
    result.update(options=opts, bytes=nbytes)
    print(
        path.stem,
        result["counts_ok"],
        result["passed"],
        [round(m["iou"], 5) for m in result["sizes"].values()],
        [m["lost"] for m in result["sizes"].values()],
        nbytes,
        flush=True,
    )
    save_json(path, result)
    return result


def consistency(inputs, renders):
    """Prefer a consistent input-size trace. Ties prioritize v0 quality."""
    from quality import metrics

    scores = []
    for index, candidate in enumerate(renders):
        rows = [metrics(a, b) for a, b in zip(inputs, candidate[256], strict=True)]
        scores.append(
            [
                m["iou"] - 0.002 * (index != 0) - 0.012 * m["changed"] - 0.1 * m["lost"]
                for m in rows
            ]
        )
    return np.argmax(scores, axis=0)


def combine(paths, indices, side):
    return compile_otf(
        {"side": side, "paths": [paths[j][i] for i, j in enumerate(indices)]},
        SIZES,
        font_args=FONT_ARGS,
    )


def audit(args):
    rows, font, signature = rows_for(args.root, args.part, args.limit)
    master = Master(font, rows)
    data = master.images(256)
    label = f"{args.model.stem}-r{args.steps}" + (
        f"-n{args.limit}" if args.limit else ""
    )
    out = args.root / "contours" / args.part
    paths, meta = traced(
        out / (label + ".json.gz"), data, args.model, args.steps, signature
    )
    print("traced", len(data), len(paths), flush=True)
    refs = {s: master.images(s) for s in SIZES}
    renders = []
    for i, strings in enumerate(paths):
        output, nbytes, over = compile_otf(
            {"side": meta["side"], "paths": strings}, SIZES, font_args=FONT_ARGS
        )
        emit(
            out / f"{label}-v{i}.json",
            master.ids,
            refs,
            output,
            over,
            nbytes,
            variant=i,
            metadata=meta,
        )
        renders.append(output)
    best = consistency(data, renders)
    final, nbytes, over = combine(paths, best, meta["side"])
    emit(
        out / f"{label}-source.json",
        master.ids,
        refs,
        final,
        over,
        nbytes,
        metadata=meta,
        choices=best.tolist(),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("model", type=Path)
    p.add_argument("--steps", type=int, choices=[1, 4, 8], default=1)
    p.add_argument("--part", choices=["validation", "gj"], default="validation")
    p.add_argument("--limit", type=int)
    audit(p.parse_args())
