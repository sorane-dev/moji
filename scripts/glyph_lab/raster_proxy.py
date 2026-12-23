"""Estimate threshold crossings during small-size rendering from a single 256px input.

A local residual MLP models the difference between ideal area reduction and
the font rasterizer. It does not need an outline or a small reference at inference.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from fidelity import Master
from highres import IPAMJ
from metrics import save_json
from prepare import digest
from quality import aggregate, metrics
from sklearn.neural_network import MLPRegressor

WIDTH = {24: 16, 48: 10}


def area(raw, size):
    n, w, h = raw.shape
    if w != h or size > w:
        raise ValueError("expected square input to downsample")
    if size == w:
        return raw
    if w % size == 0:
        mean = raw.reshape(n, size, w // size, size, w // size).mean(axis=(2, 4))
        return np.rint(mean).astype(np.uint8)
    span = w / size
    left = (np.arange(size) * span)[:, None]
    pixels = np.arange(w)[None, :]
    overlap = np.minimum(pixels + 1, left + span) - np.maximum(pixels, left)
    kernel = (np.maximum(0.0, overlap) / span).astype(np.float32)
    return np.clip(np.rint(kernel @ raw.astype(np.float32) @ kernel.T), 0, 255).astype(
        np.uint8
    )


def features(raw, size, band=24):
    if raw.shape[1:] != (256, 256) or raw.dtype != np.uint8:
        raise ValueError("256px grayscale input required")
    w = WIDTH[size]
    estimate = area(raw, size)
    i, y, x = np.where((estimate >= 128 - band) & (estimate <= 127 + band))
    pos = (np.stack([y, x], 1) + 0.5) * (256 / size)
    yy, xx = np.round(pos).astype(int).T
    offset = pos - np.round(pos)
    padded = np.pad(raw, ((0, 0), (w // 2, w // 2), (w // 2, w // 2)))
    windows = np.lib.stride_tricks.sliding_window_view(padded, (w, w), axis=(1, 2))
    p = windows[i, yy, xx].reshape(len(i), w * w).astype(np.float32) / 255.0 - 0.5
    feature = np.hstack(
        [p, offset * 2, ((estimate[i, y, x].astype(float) - 127.5) / 32)[:, None]]
    )
    return feature.astype(np.float32), (i, y, x), estimate


def parameters(model):
    return {f"W{i}": v for i, v in enumerate(model.coefs_)} | {
        f"b{i}": v for i, v in enumerate(model.intercepts_)
    }


def adjust(data, params):
    z, indices, estimate = data
    out = estimate.copy()
    if len(z):
        for i in range(3):
            z = z @ params[f"W{i}"] + params[f"b{i}"]
            if i < 2:
                z = np.maximum(z, 0)
        out[indices] = np.clip(
            np.rint(estimate[indices] + z[:, 0] * 12.0), 0, 255
        ).astype(np.uint8)
    return out


def estimate(raw, size, path):
    meta = json.loads(path.with_suffix(".json").read_text())
    if digest(path) != meta["sha256"] or size != meta["size"]:
        raise ValueError("invalid proxy")
    with np.load(path, allow_pickle=False) as a:
        params = dict(a)
    return np.concatenate(
        [
            adjust(features(raw[i : i + 128], size), params)
            for i in range(0, len(raw), 128)
        ]
    )


def master(root, part):
    src = root / part / "manifest.json"
    manifest = json.loads(src.read_text())
    if manifest["sources"][str(IPAMJ)] != digest(IPAMJ):
        raise ValueError("unexpected teacher")
    return manifest["rows"]


def train(root, size, count, epochs):
    rows = master(root, "train")
    if count > len(rows) or count < 1:
        raise ValueError("invalid training count")
    print("sampling", size, count, flush=True)
    batches = []
    for j in range(0, count, 128):
        font = Master(IPAMJ, rows[j : min(j + 128, count)])
        raw = font.images(256)
        small = font.images(size)
        xx, i, approx = features(raw, size, 16 if size == 24 else 8)
        label = (small[i].astype(np.float32) - approx[i]) / 12.0
        batches.append((xx, label))
    x, y = (np.concatenate(a) for a in zip(*batches, strict=True))
    del batches
    print("examples", size, x.shape, y.std() * 12, flush=True)
    validation = Master(IPAMJ, master(root, "validation"))
    vx = features(validation.images(256), size)
    vy = validation.images(size)
    mlp = MLPRegressor(
        hidden_layer_sizes=(128, 64),
        activation="relu",
        batch_size=1024,
        random_state=133,
        learning_rate_init=0.002,
        alpha=0.001,
    )
    path = root / f"proxy{size}.npz"
    best = float("inf")
    trials = []
    for epoch in range(1, epochs + 1):
        mlp.partial_fit(x, y)
        if epoch % 3 and epoch != epochs:
            continue
        params = parameters(mlp)
        out = adjust(vx, params)
        m = aggregate([metrics(a, b) for a, b in zip(vy, out, strict=True)])
        err = float(np.sqrt(np.mean((out.astype(float) - vy)[vx[1]] ** 2)))
        trials.append(
            {"epoch": epoch, "stats": m, "rmse": err, "loss": float(mlp.loss_)}
        )
        print("validation", epoch, m["changed"], m["lost"], round(err, 4), flush=True)
        if err < best:
            best = err
            chosen = epoch
            np.savez(path, **params)
    save_json(
        path.with_suffix(".json"),
        {
            "size": size,
            "train": digest(root / "train/manifest.json"),
            "validation": digest(root / "validation/manifest.json"),
            "count": count,
            "examples": len(x),
            "trials": trials,
            "epoch": chosen,
            "sha256": digest(path),
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--size", type=int, choices=WIDTH, required=True)
    p.add_argument("--count", type=int, default=24576)
    p.add_argument("--epochs", type=int, default=24)
    args = p.parse_args()
    train(args.root, args.size, args.count, args.epochs)
