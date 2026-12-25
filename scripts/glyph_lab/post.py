"""Recover sharper terminals from a source and a frozen style prediction.

Train only on a fresh block of the training split. The target is the rendered
256px CFF master, including the rounding applied by the font builder.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from highres import images
from metrics import save_json
from outline import compile_otf
from prepare import digest
from scipy import ndimage as ndi
from sklearn.neural_network import MLPRegressor
from subpixel import cells


def edge_indices(pred):
    # Focus computation near the boundary, keeping uniform interiors unchanged.
    hi = ndi.maximum_filter(pred, 3)
    lo = ndi.minimum_filter(pred, 3)
    return np.nonzero(((hi - lo) > 24) | ((pred > 12) & (pred < 243)))


def features(src, pred, idx, width):
    def get(x):
        a = np.lib.stride_tricks.sliding_window_view(
            np.pad(x, width // 2), (width, width)
        )[idx]
        return a.reshape(len(idx[0]), width * width)

    return np.concatenate([get(src), get(pred)], axis=1)


def context_features(src, pred, idx, width, context):
    from weight import multiscale

    return np.concatenate(
        [multiscale(a, idx, width, context) for a in (src, pred)], axis=1
    )


def sample(src, pred, teacher, width, count, context=0):
    from detail_eval import as128

    rng = np.random.default_rng(133)
    n = len(src) * count
    x = np.empty((n, (width**2 + context**2) * 2), np.uint8)
    y = np.empty((n, 4), np.int16)
    for i, (orig, before, actual) in enumerate(zip(src, pred, teacher, strict=True)):
        iy, ix = edge_indices(as128(before[None])[0])
        sel = rng.choice(len(iy), count, replace=len(iy) < count)
        idx = (iy[sel], ix[sel])
        row = slice(i * count, (i + 1) * count)
        if context:
            x[row] = context_features(orig, before, idx, width, context)
        else:
            x[row] = features(orig, before, idx, width)
        y[row] = cells(actual, 128)[idx].reshape(count, 4)
        if context:
            y[row] -= cells(before, 128)[idx].reshape(count, 4)
    x = x.astype(np.float32)
    x /= 255
    x -= 0.5
    return x, y.astype(np.float32) / 255.0 - (0.0 if context else 0.5)


def train(a):
    from detail_eval import from_masks, model

    path = a.root / "train"
    spec = model(a.base)
    if spec["side"] != (256 if a.context else 128) or (
        spec["guide"] and "coarse" not in spec
    ):
        raise ValueError("use context for single-image native 256px models only")
    source = images(path, "src", spec["side"])
    start = a.offset
    stop = start + a.count
    if not 0 <= start < stop <= len(source):
        raise ValueError("invalid training block")
    history = json.loads((a.base / "training.json").read_text())
    # Check the full fine-tuning lineage against the independent training block.
    if "coarse" in spec:
        from coarse import verify

        verify(a.root, history[-1]["pairs"])
    while history:
        meta = history[-1]
        if (
            Path(meta["input"]).resolve()
            not in [
                (path / name).resolve()
                for name in ("src128.raw", "src256.raw", "coarse256.raw")
            ]
            or meta["pairs"] + meta.get("offset", 0) > start
        ):
            raise ValueError("stage-one training overlaps the refinement block")
        history = (
            json.loads((Path(meta["initial"]).parent / "training.json").read_text())
            if meta.get("initial")
            else []
        )
    src = source[start:stop]
    rows = json.loads((a.root / "train.json").read_text())[start:stop]
    if (
        digest(a.root / "train.json")
        != json.loads((path / "manifest.json").read_text())["sources"][
            str(a.root / "train.json")
        ]
    ):
        raise ValueError("changed teacher definitions")
    pred = from_masks(spec, src)
    print("inference", pred.shape, flush=True)
    teacher, _, outside = compile_otf(
        {"glyphs": [r["kage"] for r in rows], "dependencies": {}, "gothic": True}, [256]
    )
    x, y = sample(src, pred, teacher[256], a.width, a.patches, a.context)
    print("supervision", x.shape, "clipped targets", len(outside[256]), flush=True)
    mlp = MLPRegressor(
        hidden_layer_sizes=(96, 64),
        activation="relu",
        batch_size=1024,
        learning_rate_init=0.0015,
        alpha=0.001,
        random_state=133,
    )
    history = []
    for epoch in range(1, a.epochs + 1):
        mlp.partial_fit(x, y)
        print("epoch", epoch, mlp.loss_, flush=True)
        history.append(float(mlp.loss_))
    np.savez(
        a.output,
        **{f"W{i}": w for i, w in enumerate(mlp.coefs_)},
        **{f"b{i}": b for i, b in enumerate(mlp.intercepts_)},
    )
    save_json(
        a.output.with_suffix(".json"),
        {
            "width": a.width,
            "count": a.count,
            "offset": start,
            "patches": a.patches,
            "context": a.context,
            "loss": history,
            "base": spec,
            "training": digest(path / "manifest.json"),
            "sha256": digest(a.output),
        },
    )


def refine(spec, src, pred):
    from detail_eval import as128

    archive = Path(spec["path"])
    if digest(archive) != spec["sha256"] or src.shape != pred.shape:
        raise ValueError("invalid refinement input")
    with np.load(archive, allow_pickle=False) as data:
        params = dict(data)
    w = spec["width"]
    context = spec.get("context", 0)
    if pred.shape[1:] != ((256, 256) if context else (128, 128)):
        raise ValueError("unexpected postprocessing dimensions")
    out = np.empty((len(pred), 256, 256), np.uint8)
    for i, (x, y) in enumerate(zip(src, pred, strict=True)):
        idx = edge_indices(as128(y[None])[0])
        patch = (
            context_features(x, y, idx, w, context)
            if context
            else features(x, y, idx, w)
        )
        z = patch.astype(np.float32) / 255.0 - 0.5
        for j in range(3):
            z = z @ params[f"W{j}"] + params[f"b{j}"]
            if j < 2:
                z = np.maximum(z, 0)
        tile = cells(out[i], 128)
        tile[:] = cells(y, 128) if context else y[:, :, None, None]
        delta = z.reshape(-1, 2, 2)
        expected = tile[idx] + delta * 255 if context else (delta + 0.5) * 255
        tile[idx] = np.clip(np.rint(expected), 0, 255).astype(np.uint8)
    return out


def validate(a):
    from detail_eval import measure, reference
    from study import PRECISE

    meta = json.loads(a.output.with_suffix(".json").read_text())
    spec = {
        **meta["base"],
        **PRECISE,
        "post": {
            "path": str(a.output.resolve()),
            "width": meta["width"],
            "sha256": meta["sha256"],
            "context": meta.get("context", 0),
        },
    }
    measure(
        a.root,
        "validation",
        a.output.stem,
        spec,
        reference(a.root, "validation"),
        "style",
        save_tiles=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("base", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--width", type=int, default=9)
    p.add_argument("--context", type=int, default=0)
    p.add_argument("--patches", type=int, default=384)
    p.add_argument("--count", type=int, default=4096)
    p.add_argument("--offset", type=int, default=8192)
    p.add_argument("--epochs", type=int, default=18)
    p.add_argument("--validate-only", action="store_true")
    a = p.parse_args()
    if (
        a.width < 1
        or (a.width % 2 == 0) != bool(a.context)
        or (a.context and (a.context < 1 or a.context % 2 == 0))
    ):
        p.error("expected odd width for 128px, even width and odd context for 256px")
    if not a.validate_only:
        train(a)
    validate(a)
