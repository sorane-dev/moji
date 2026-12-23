"""Continuous light-to-bold Mincho transfer from Bunsen or real Noto masters."""

import argparse
import json
from pathlib import Path

import numpy as np
from detail_eval import as128, calibrate, choose, model, phase_average
from distance import encode
from highres import images
from metrics import evaluate, save_json, summary
from outline import compile_otf, roundtrip, set_origin
from prepare import CATALOG, SOURCES, digest, render
from quality import SIZES, compare
from raster_proxy import parameters
from scipy import ndimage as ndi
from sklearn.neural_network import MLPRegressor
from study import PRECISE, check_spec
from subpixel import cells

ANCHORS = (300, 400, 500, 700)
AUDIT = (300, 550, 700)
NOTO = {300: "Light", 400: "Regular", 500: "Medium", 700: "Bold"}


def master_files(root):
    manifest = json.loads((root / "train/manifest.json").read_text())
    if manifest.get("font_pair") != "noto":
        return {}
    return {w: SOURCES / f"fonts/NotoSerifCJK-{label}.ttc" for w, label in NOTO.items()}


def actual_master(path, w, rows, sizes):
    import freetype as ft
    from fontTools.ttLib import TTFont

    face = ft.Face(str(path), index=0)
    with TTFont(path, fontNumber=0, lazy=True) as font:
        if font["OS/2"].usWeightClass != w or face.family_name != b"Noto Serif CJK JP":
            raise ValueError("wrong source master")
    gids = [face.get_char_index(r["codepoint"]) for r in rows]
    tiles = {}
    overflow = {}
    for s in sizes:
        set_origin(face, s)
        outside = []
        tiles[s] = np.stack([render(face, gid, s, outside) for gid in gids])
        overflow[s] = [i + 1 for i, gid in enumerate(gids) if gid in outside]
    return tiles, overflow


def reference(root, part, w, limit=None, sizes=SIZES):
    if not 300 <= w <= 700:
        raise ValueError("weight outside the calibrated range")
    manifest = json.loads((root / part / "manifest.json").read_text())
    if manifest.get("font_pair") == "noto":
        files = master_files(root)
        if digest(files[400]) != manifest["sources"][str(files[400])]:
            raise ValueError("different Noto Regular master")
        return actual_master(files[w], w, manifest["rows"][:limit], sizes)
    if part == "gj":
        catalog = json.loads(CATALOG.read_text())
        lookup = {r["figure_name"].lower(): r["kage"] for r in catalog["items"]}
        glyphs = [lookup[r["id"]] for r in manifest["rows"][:limit]]
        dependencies = catalog["dependencies"]
        source = CATALOG
    else:
        source = root / f"{part}.json"
        glyphs = [r["kage"] for r in json.loads(source.read_text())[:limit]]
        dependencies = {}
    if digest(source) != manifest["sources"][str(source)]:
        raise ValueError("changed source")
    tiles, _, overflow = compile_otf(
        {"glyphs": glyphs, "dependencies": dependencies, "weight": w}, sizes
    )
    return tiles, overflow


def indices(ink):
    if len(ink) == 256:
        ink = np.rint(ink.reshape(128, 2, 128, 2).mean(axis=(1, 3))).astype(np.uint8)
    return np.nonzero((ndi.maximum_filter(ink, 5) - ndi.minimum_filter(ink, 5)) > 8)


def features(src, idx, width):
    step = len(src) // 128
    if step not in (1, 2) or (width - step) % 2 or width < step:
        raise ValueError("the patch centre must coincide with a 2x2 output cell")
    padding = (width - step) // 2
    grid = np.lib.stride_tricks.sliding_window_view(
        np.pad(src, padding), (width, width)
    )
    a = grid[idx[0] * step, idx[1] * step]
    return a.reshape(len(idx[0]), width * width)


def multiscale(src, idx, width, context=0):
    local = features(src, idx, width)
    if not context:
        return local
    if len(src) != 256 or context % 2 != 1 or context <= 0:
        raise ValueError("context expects a 256px source and an odd 128px window")
    coarse = features(as128(src[None])[0], idx, context)
    return np.concatenate([local, coarse], axis=1)


def matrix(patches, w, hinge=False):
    width = patches.shape[1]
    data = np.empty((len(patches), width + (2 if hinge else 1)), np.float32)
    data[:, :width] = patches
    data[:, :width] /= 255.0
    data[:, :width] -= 0.5
    data[:, width] = (np.asarray(w) - 400) / 150.0
    if hinge:
        data[:, width + 1] = np.abs(data[:, width])
    return data


def starting_ink(src, idx):
    if len(src) == 128:
        return np.repeat(src[idx][:, None], 4, axis=1)
    return cells(src, 128)[idx].reshape(-1, 4)


def field_condition(weight):
    """Linear interpolation in contour distance, anchored at the source image."""
    if not 300 <= weight <= 700:
        raise ValueError("weight outside interpolation range")
    end = 300 if weight < 400 else 700
    return end, (weight - 400) / (end - 400)


def interpolate_field(source, delta, amount):
    if not 0.0 <= amount <= 1.0:
        raise ValueError("extrapolation is not supported")
    if amount == 0:
        return source.copy()
    # encode uses 32 levels per pixel. Blend in distance units before
    # thresholding instead of blending opaque masks with incompatible edges.
    raw = encode(source).astype(np.float32)
    dest = np.clip(raw + 255.0 * delta, 0.0, 255.0)
    field = raw + amount * (dest - raw)
    return np.rint(
        np.clip(127.5 + (field - 127.5) * (255.0 / 32.0), 0.0, 255.0)
    ).astype(np.uint8)


def fit(a):
    if a.field and (a.side != 256 or a.residual or a.anchors != [300, 700]):
        raise ValueError(
            "distance displacement requires 256px and Light/Bold endpoints"
        )
    src = images(a.root / "train", "src", a.side)[: a.count]
    if len(src) != a.count:
        raise ValueError("insufficient samples")
    rng = np.random.default_rng(133)
    # Reuse the same source positions across the training weights.
    n = len(src) * a.patches
    idxs = []
    x = np.empty((n, a.width**2 + a.context**2), np.uint8)
    base = np.empty((n, 4), np.uint8)
    y = np.empty((len(a.anchors), n, 4), np.uint8)
    for i, tile in enumerate(src):
        iy, ix = indices(tile)
        draw = rng.choice(len(iy), a.patches, replace=len(iy) < a.patches)
        idx = iy[draw], ix[draw]
        idxs.append(idx)
        block = slice(i * a.patches, (i + 1) * a.patches)
        x[block] = multiscale(tile, idx, a.width, a.context)
        base[block] = starting_ink(encode(tile) if a.field else tile, idx)
    for j, w in enumerate(a.anchors):
        truth, outside = reference(a.root, "train", w, a.count, [256])
        for i, tile in enumerate(truth[256]):
            y[j, i * a.patches : (i + 1) * a.patches] = cells(
                encode(tile) if a.field else tile, 128
            )[idxs[i]].reshape(-1, 4)
        print(w, "targets", len(src), "outside", len(outside[256]), flush=True)
    features_all = matrix(
        np.tile(x, (len(a.anchors), 1)), np.repeat(a.anchors, n), a.hinge
    )
    labels = (
        (y.astype(np.float32) - base).reshape(-1, 4) / 255.0
        if a.residual or a.field
        else y.reshape(-1, 4).astype(np.float32) / 255.0 - 0.5
    )
    mlp = MLPRegressor(
        hidden_layer_sizes=(96, 64),
        batch_size=1024,
        alpha=0.001,
        random_state=133,
        learning_rate_init=0.0017,
    )
    losses = []
    for epoch in range(a.epochs):
        mlp.partial_fit(features_all, labels)
        losses.append(float(mlp.loss_))
        print("epoch", epoch + 1, mlp.loss_, flush=True)
    output = Path(a.output)
    np.savez(output, **parameters(mlp))
    save_json(
        output.with_suffix(".json"),
        {
            "width": a.width,
            "side": a.side,
            "anchors": a.anchors,
            "fonts": {
                str(w): digest(path)
                for w, path in master_files(a.root).items()
                if w in a.anchors
            },
            "n": len(src),
            "context": a.context,
            "residual": a.residual,
            "field": a.field,
            "hinge": a.hinge,
            "patches": a.patches,
            "loss": losses,
            "model": digest(output),
            "training": digest(a.root / "train/manifest.json"),
        },
    )


def infer(path, src, w):
    if w < 300 or w > 700:
        raise ValueError("outside the learned range")
    meta = description(path)
    if meta["model"] != digest(path) or meta.get("side", 128) != src.shape[1]:
        raise ValueError("changed weight model")
    if "spec" in meta:
        from font_teacher import level

        return phase_average(meta["spec"], src, np.full(src.shape, level(w), np.uint8))
    with np.load(path, allow_pickle=False) as data:
        params = dict(data)
    condition, amount = field_condition(w) if meta.get("field") else (w, 1.0)
    pred = np.empty((len(src), 256, 256), np.uint8)
    for i, tile in enumerate(src):
        idx = indices(tile)
        x = matrix(
            multiscale(tile, idx, meta["width"], meta.get("context", 0)),
            condition,
            meta.get("hinge", False),
        )
        for j in range(3):
            x = x @ params[f"W{j}"] + params[f"b{j}"]
            if j < 2:
                x = np.maximum(x, 0)
        if meta.get("field"):
            delta = np.zeros_like(tile, dtype=np.float32)
            cells(delta, 128)[idx] = x.reshape(-1, 2, 2)
            pred[i] = interpolate_field(tile, delta, amount)
            continue
        result = cells(pred[i], 128)
        result[:] = tile[:, :, None, None] if len(tile) == 128 else cells(tile, 128)
        ink = (
            x * 255 + starting_ink(tile, idx)
            if meta.get("residual")
            else (x + 0.5) * 255
        )
        result[idx] = np.clip(np.rint(ink), 0, 255).astype(np.uint8).reshape(-1, 2, 2)
    return pred


def description(path):
    if path.suffix == ".npz":
        return json.loads(path.with_suffix(".json").read_text())
    if path.suffix != ".bpk":
        raise ValueError("need .npz or .bpk")
    epoch = int(path.stem.split("-")[-1])
    entry = json.loads((path.parent / "training.json").read_text())[epoch - 1]
    spec = model(path.parent, epoch)
    check_spec(spec)
    if not (
        spec["guide"]
        and Path(entry["guide"]).name == "condition256.raw"
        and Path(entry["target"]).name == "weights256.raw"
        and Path(spec["checkpoint"]) == path.resolve()
    ):
        raise ValueError("unexpected conditional model")
    return {"spec": spec, "model": spec["sha256"], "side": spec["side"]}


def name_for(path):
    return (
        (path.parent.name + "-" + path.stem.split("-")[-1])
        if path.suffix == ".bpk"
        else path.stem
    )


def control(raw, amount):
    # A scalar erosion/dilation baseline, tuned only on the same validation set.
    operation = ndi.maximum_filter if amount > 0 else ndi.minimum_filter
    radius = int(abs(amount))
    fraction = abs(amount) - radius
    for _ in range(radius):
        raw = operation(raw, (1, 3, 3))
    if fraction == 0:
        return raw
    filtered = operation(raw, (1, 3, 3))
    return np.rint(raw * (1 - fraction) + fraction * filtered).astype(np.uint8)


def audit(a):
    folder = a.root / name_for(a.output)
    out = folder / a.part
    out.mkdir(exist_ok=True, parents=True)
    path = a.root / a.part
    ids = [r["id"] for r in json.loads((path / "manifest.json").read_text())["rows"]]
    side = description(a.output).get("side", 128)
    src = images(path, a.view, side)
    for w in a.weights:
        ref, overflow = reference(a.root, a.part, w)
        pred = infer(a.output, src, w)
        plan = folder / f"w{w}.json"
        if a.part == "validation":
            if a.view != "src":
                raise ValueError("calibrate on in-family sources only")
            best, _ = choose(pred, ref[128])

            def trial(level, truth=ref[side]):
                score = summary(evaluate(truth, control(src, level)))
                return (
                    score["iou"]
                    - (0.15 * score["topology"] + 0.5 * score["lost"]) / score["n"]
                )

            level = max(
                [
                    (1 if w > 400 else -1) * i / 10
                    for i in range(1 + 10 * (side // 128))
                ],
                key=trial,
            )
            settings = {
                "model": digest(a.output),
                "weight": w,
                "control": level,
                "tuning": best["tuning"],
            }
            save_json(plan, settings)
        settings = json.loads(plan.read_text())
        if settings["weight"] != w or settings["model"] != digest(a.output):
            raise ValueError("changed weight plan")
        for name, tile in (
            ("control", control(src, settings["control"])),
            ("model", calibrate(pred, settings["tuning"])),
        ):
            rendered, nbytes, over = roundtrip(
                tile, SIZES, fractional=True, factor=512 // tile.shape[1], **PRECISE
            )
            result = compare(ref, rendered, over, ids)
            result.update(
                bytes=nbytes,
                settings=settings,
                input=a.view,
                reference_overflow=overflow,
                manifest=digest(path / "manifest.json"),
            )
            label = f"{a.view}-{w}-{name}"
            save_json(out / (label + ".json"), result)
            for s, data in rendered.items():
                data.tofile(out / f"{label}-{s}.raw")
            print(label, result["sizes"]["128"], "passed", result["passed"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["train", "audit"])
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--width", type=int, default=11)
    p.add_argument("--side", type=int, choices=[128, 256], default=128)
    p.add_argument("--context", type=int, default=0)
    p.add_argument("--residual", action="store_true")
    p.add_argument("--field", action="store_true")
    p.add_argument("--hinge", action="store_true")
    p.add_argument("--count", type=int, default=2048)
    p.add_argument("--epochs", type=int, default=18)
    p.add_argument("--patches", type=int, default=320)
    p.add_argument("--view", choices=["src", "ref"], default="src")
    p.add_argument("--part", choices=["validation", "test", "gj"], default="validation")
    p.add_argument("--weights", type=int, nargs="+", default=AUDIT)
    p.add_argument("--anchors", type=int, nargs="+", choices=ANCHORS, default=ANCHORS)
    a = p.parse_args()
    if a.action == "train" and (a.width < 1 or (a.width - a.side // 128) % 2):
        p.error("expected odd width for 128px or even width for 256px")
    if a.context and (a.side != 256 or a.context < 1 or a.context % 2 == 0):
        p.error("a positive odd context requires a 256px input")
    (fit if a.action == "train" else audit)(a)
