"""Estimate the risk of a changed connection from the input and outline renderings.

Secondary supervision uses new MJ training rows. All features, including areas,
candidate masks and the small-size surrogate, are available without a reference
font. Estimate risk at locally non-simple pixels of the thresholded mask.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from metrics import save_json
from prepare import digest
from qa_data import candidates
from raster_proxy import area, estimate, parameters
from scipy import ndimage as ndi
from scipy.special import expit
from sklearn.neural_network import MLPClassifier

RING = np.array([0, 1, 2, 3, 5, 6, 7, 8])
ADJACENT = [1, 3, 5, 7]


def critical_table():
    # A non-simple flip may create or remove a component or a counter.
    lut = np.zeros(256, bool)
    for i in range(256):
        a = np.zeros(9, bool)
        a[RING] = [(i >> b) & 1 for b in range(8)]
        _, ink = ndi.label(a.reshape(3, 3), np.ones((3, 3), bool))
        a[4] = True
        white, _ = ndi.label(~a.reshape(3, 3))
        background = len(set(white.ravel()[ADJACENT]) - {0})
        lut[i] = ink != 1 or background != 1
    return lut


CRITICAL = critical_table()


def windows(tiles, idx):
    padded = np.pad(tiles, ((0, 0), (1, 1), (1, 1)))
    view = np.lib.stride_tricks.sliding_window_view(padded, (3, 3), axis=(1, 2))
    return view[idx].reshape(len(idx[0]), 9)


def sensitive(patches):
    bits = (patches[:, RING] >= 128).astype(np.uint8)
    pattern = bits @ (1 << np.arange(8))
    return CRITICAL[pattern]


def sample(raw, tiles, proxy, convolution=None):
    n, s, _ = tiles[0].shape
    if s not in (24, 48) or len(raw) != n or len(proxy) != n:
        raise ValueError("incompatible inputs")
    grid = area(raw, s)
    group = np.stack(tiles, axis=-1)
    mean = group.mean(axis=3, dtype=np.float32)
    low = np.minimum(group.min(axis=3), proxy)
    high = np.maximum(group.max(axis=3), proxy)
    if convolution is not None:
        low = np.minimum(low, convolution)
        high = np.maximum(high, convolution)
    idx = np.nonzero((high >= 116) & (low < 140))
    center = group[idx].astype(np.float32) - 127.5
    # The positions of the boundaries on the original 256px grid carry a
    # three-phase pattern for both 24 and 48.
    location = (np.stack(idx[1:], axis=1) + 0.5) * (256 / s)
    phase = location - np.rint(location)
    stack = [
        center / 10.0,
        np.mean(center, axis=1, keepdims=True) / 6.0,
        np.std(center, axis=1, keepdims=True) / 6.0,
        phase * 2,
    ]
    crit = []
    for a in (grid, proxy, mean):
        patch = windows(a, idx).astype(np.float32)
        crit.append(sensitive(patch))
        stack.extend([(patch[:, 4:5] - 127.5) / 6.0, (patch[:, RING] - 127.5) / 128.0])
    if convolution is not None:
        patch = windows(convolution, idx)
        stack.extend([(patch[:, 4:5] - 127.5) / 4.0, (patch[:, RING] - 127.5) / 128.0])
        crit.append(sensitive(patch))
    flags = np.stack(crit, axis=1)
    stack.append(flags)
    return np.hstack(stack).astype(np.float32), idx, mean, flags.any(axis=1)


def probability(x, params):
    for i in range(3):
        x = x @ params[f"W{i}"] + params[f"b{i}"]
        if i < 2:
            x = np.maximum(x, 0.0)
    return expit(x[:, 0])


def phase_estimate(root, raw, size):
    from phase import load as encoder
    from phase import predict

    return predict(encoder(root / f"phase{size}.npz", size), raw, size)


def train(root, size, epochs, with_phase=False):
    rows, master, tiles = candidates(root, "train")
    raw = master.images(256)
    proxy = estimate(raw, size, root / f"proxy{size}.npz")
    teacher = master.images(size)
    if with_phase:
        for s in (24, 48):
            old = json.loads((root / f"proxy{s}.json").read_text())
            meta = json.loads((root / f"phase{s}.json").read_text())
            if (
                meta["count"] > old["count"]
                or meta["training"] != old["train"]
                or meta["validation"] != old["validation"]
            ):
                raise ValueError("phase samples overlap critical classifier training")
        convolution = phase_estimate(root, raw, size)
    pieces = []
    for start in range(0, len(rows), 128):
        block = slice(start, start + 128)
        x, idx, _, _ = sample(
            raw[block],
            [a[block] for a in tiles[size]],
            proxy[block],
            convolution[block] if with_phase else None,
        )
        pieces.append((x, teacher[block][idx] >= 128))
    x, y = [np.concatenate(group) for group in zip(*pieces, strict=True)]
    print(size, "examples", x.shape, float(y.mean()), flush=True)
    mlp = MLPClassifier(
        hidden_layer_sizes=(96, 48),
        alpha=0.001,
        batch_size=1024,
        learning_rate_init=0.002,
        random_state=133,
    )
    curve = []
    for i in range(epochs):
        mlp.partial_fit(x, y, classes=np.array([False, True]))
        curve.append(float(mlp.loss_))
        if (i + 1) % 5 == 0:
            print(size, i + 1, mlp.loss_, flush=True)
    dest = root / ("phase" if with_phase else "qa") / f"critical{size}.npz"
    dest.parent.mkdir(exist_ok=True)
    params = parameters(mlp)
    np.testing.assert_allclose(
        probability(x[:32], params), mlp.predict_proba(x[:32])[:, 1], atol=1e-6
    )
    np.savez(dest, **params)
    save_json(
        dest.with_suffix(".json"),
        {
            "size": size,
            "sample": digest(root / "qa/train/manifest.json"),
            "model": digest(dest),
            "proxy": digest(root / f"proxy{size}.npz"),
            **({"phase": digest(root / f"phase{size}.npz")} if with_phase else {}),
            "n": len(rows),
            "examples": len(x),
            "loss": curve,
        },
    )


def load(root, s, with_phase=False):
    path = root / ("phase" if with_phase else "qa") / f"critical{s}.npz"
    meta = json.loads(path.with_suffix(".json").read_text())
    if meta["model"] != digest(path) or meta["proxy"] != digest(root / f"proxy{s}.npz"):
        raise ValueError("changed gate checkpoint")
    if with_phase and meta.get("phase") != digest(root / f"phase{s}.npz"):
        raise ValueError("changed phase checkpoint")
    with np.load(path, allow_pickle=False) as f:
        return dict(f)


def estimate_risk(raw, tiles, proxy, params, convolution=None):
    """Predict per-candidate soft mismatch costs and the likely reference mask."""
    x, idx, mean, critical = sample(raw, tiles, proxy, convolution)
    if params is None and convolution is not None:
        p = expit((convolution[idx] - 127.5) / 1.2)
    else:
        p = probability(x, params)
    hard = np.rint(mean).astype(np.uint8)
    hard[idx] = np.where(p >= 0.5, 255, 0)
    n = len(raw)
    risks = []
    for tile in tiles:
        disputed = critical | sensitive(windows(tile, idx))
        errors = np.where(tile[idx] >= 128, 1.0 - p, p)
        severity = np.minimum(errors, 0.9999) * np.where(disputed, 1.0, 0.005)
        risks.append(np.bincount(idx[0], weights=-np.log1p(-severity), minlength=n))
    return hard, np.stack(risks)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--phase", action="store_true")
    args = p.parse_args()
    for size in (24, 48):
        train(args.root, size, args.epochs, args.phase)
