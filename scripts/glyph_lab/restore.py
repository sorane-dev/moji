"""Restore the 256px coverage distribution expected by the contour model.

The renderer used for the glyph editor has its own antialiasing. Supervise
with independent FreeType renders at the exact same em and glyph order.
"""

import argparse
import random
from pathlib import Path

import numpy as np
from comparison import read
from contours import rows_for
from detail_eval import as128
from fidelity import Master
from highres import IPAMJ, images, render_split
from metrics import save_json
from natural import previous
from prepare import ROOT, digest, split
from raster_proxy import parameters
from scipy import ndimage as ndi
from sklearn.neural_network import MLPRegressor
from subpixel import cells
from weight import features, starting_ink

FORMATS = {
    "editor128": (128, 9, 1.0),
    "editor256": (256, 10, 6.0),
    "ft128": (128, 9, 1.0),
}


def reserve(root, legacy, parents):
    used = previous(root, legacy, parents)
    for name, parts in (
        ("noto", ["validation", "test"]),
        ("qa", ["validation", "test", "confirm"]),
    ):
        for part in parts:
            used.update(
                r["codepoint"]
                for r in read(root / name / part / "manifest.json")["rows"]
            )
    pool = [
        r
        for r in read(root / "full/split.json")["splits"]["test"]
        if r["codepoint"] not in used
    ]
    random.Random(450).shuffle(pool)
    rows = pool[:480]
    if len(rows) != 480 or any(split(r["radical"]) != "test" for r in rows):
        raise ValueError("not enough fresh test characters")
    for r in rows:
        r["strokes"] = r["kage"].count("$") + 1
    source = root / "raster.json"
    if source.exists() and read(source) != rows:
        raise ValueError("restoration test set already fixed")
    save_json(source, rows)
    render_split(root / "raster", rows, IPAMJ, {}, [128, 256], source)


def inputs(root, part, mode, count=None):
    rows, font, sig = rows_for(root, part, count)
    master = Master(font, rows)
    side = FORMATS[mode][0]
    raw = (
        master.images(side)
        if mode == "ft128"
        else images(root / part, "ref", side)[:count]
    )
    return rows, raw, master, sig


def edges(raw):
    grid = as128(raw[None])[0]
    return np.nonzero(
        (ndi.maximum_filter(grid, 3) > 0) & (ndi.minimum_filter(grid, 3) < 255)
    )


def train(root, mode, count, patches, epochs):
    rows, raw, m, sig = inputs(root, "train", mode, count)
    if len(rows) != count or any(split(r["radical"]) != "train" for r in rows):
        raise ValueError("insufficient training sample")
    side, width, gain = FORMATS[mode]
    targets = m.images(256)
    rng = np.random.default_rng(133)
    x = np.empty((count * patches, width * width), np.uint8)
    y = np.empty((count * patches, 4), np.float32)
    for i, (src, dst) in enumerate(zip(raw, targets, strict=True)):
        iy, ix = edges(src)
        draw = rng.choice(len(iy), patches, replace=len(iy) < patches)
        idx = iy[draw], ix[draw]
        block = slice(i * patches, (i + 1) * patches)
        x[block] = features(src, idx, width)
        y[block] = cells(dst, 128)[idx].reshape(-1, 4)
        y[block] -= starting_ink(src, idx)
    x = x.astype(np.float32) / 255.0 - 0.5
    y *= gain / 255.0
    model = MLPRegressor(
        hidden_layer_sizes=(96, 64),
        batch_size=1024,
        learning_rate_init=0.0018,
        alpha=0.0001,
        random_state=133,
    )
    print(
        mode,
        x.shape,
        "input rms",
        float(np.sqrt((y * y).mean()) * 255 / gain),
        flush=True,
    )
    loss = []
    for step in range(epochs):
        model.partial_fit(x, y)
        loss.append(float(model.loss_))
        if (step + 1) % 4 == 0:
            print(mode, "epoch", step + 1, loss[-1], flush=True)
    path = root / f"restore-{mode}.npz"
    np.savez(path, **parameters(model))
    save_json(
        path.with_suffix(".json"),
        {
            "mode": mode,
            "training": sig,
            "n": count,
            "patches": patches,
            "side": side,
            "width": width,
            "gain": gain,
            "loss": loss,
            "sha256": digest(path),
        },
    )


def restore(raw, mode, root):
    path = root / f"restore-{mode}.npz"
    meta = read(path.with_suffix(".json"))
    if (
        meta["sha256"] != digest(path)
        or meta["mode"] != mode
        or raw.shape[1:] != (meta["side"],) * 2
        or raw.dtype != np.uint8
        or (meta["side"], meta["width"], meta["gain"]) != FORMATS[mode]
    ):
        raise ValueError("incorrect restoration model or image format")
    with np.load(path, allow_pickle=False) as f:
        params = dict(f)
    out = np.empty((len(raw), 256, 256), np.uint8)
    for i, tile in enumerate(raw):
        idx = edges(tile)
        x = features(tile, idx, meta["width"]).astype(np.float32) / 255.0 - 0.5
        for j in range(3):
            x = x @ params[f"W{j}"] + params[f"b{j}"]
            if j < 2:
                x = np.maximum(x, 0.0)
        grid = cells(out[i], 128)
        grid[:] = tile[:, :, None, None] if len(tile) == 128 else cells(tile, 128)
        value = x * (255.0 / meta["gain"]) + starting_ink(tile, idx)
        grid[idx] = np.clip(np.rint(value), 0, 255).astype(np.uint8).reshape(-1, 2, 2)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("job", choices=["reserve", *FORMATS])
    p.add_argument("--previous", type=Path, default=ROOT / "work/issue-133/lab")
    p.add_argument("--parents", type=Path)
    p.add_argument("--count", type=int, default=4096)
    p.add_argument("--patches", type=int, default=512)
    p.add_argument("--epochs", type=int, default=24)
    a = p.parse_args()
    if a.job == "reserve":
        reserve(a.root, a.previous, a.parents)
    else:
        train(a.root, a.job, a.count, a.patches, a.epochs)
