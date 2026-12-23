"""Calibrate per-pixel evidence on a reserved suffix of the MJ training data.

The original raster regressors, phase classifier and the noise-aware network
were fitted before this suffix. Comparisons between these and the stacked
predictors happen on different primary radicals.
"""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from critical import load, phase_estimate, probability, sample, sensitive, windows
from metrics import save_json
from pixel_net import forecast
from pixel_net import load as load_net
from pixel_vote import CONTEXT, area_float
from prepare import digest
from qa_data import candidates
from raster_proxy import estimate, parameters
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier

OPTIONS = ("local", "linear", "mlp")


def inputs(root, s):
    files = [f"voting/pixel{s}.{ext}" for ext in ("json", "npz")]
    files += ["edge8-wide.npz", "phase/selection.json", "train/manifest.json"]
    return {k: digest(root / k) for k in files}


def clipped_logit(p):
    p = np.clip(p, 1e-6, 1.0 - 1e-6)
    return np.log(p) - np.log1p(-p)


def features(raw, tiles, s, root, net):
    pred = forecast(net, raw, s)
    area = area_float(raw, s)
    moving = np.abs(area - 127.5) <= 24
    # Include any site where the candidate renderers predict a different sign.
    low = np.minimum.reduce(tiles)
    high = np.maximum.reduce(tiles)
    moving |= (low < 128) & (high >= 128)
    moving |= (low >= 128) != (pred >= 0)
    prior = []
    if s != 128:
        proxy = estimate(raw, s, root / f"proxy{s}.npz")
        phase = phase_estimate(root, raw, s)
        prior.extend([(proxy.astype(np.float32) - 127.5) / 2, (phase - 127.5) / 1.5])
        for with_phase in (False, True):
            x, j, _, _ = sample(raw, tiles, proxy, phase if with_phase else None)
            guess = pred.copy()
            guess[j] = clipped_logit(probability(x, load(root, s, with_phase)))
            prior.append(guess)
            moving[j] = True
    idx = np.nonzero(moving)
    centers = np.stack([t[idx] for t in tiles], axis=1).astype(np.float32)
    signals = [
        pred[idx],
        (area[idx] - 127.5) / 2,
        *[p[idx] for p in prior],
        (centers.mean(1) - 127.5) / 2,
        (centers[:, 0] - 127.5) / 2,
    ]
    scale = np.stack(signals, axis=1).clip(-12, 12).astype(np.float32)
    patches = windows(area, idx)
    x = np.hstack(
        (
            scale / 6,
            np.tanh(scale / 2),
            np.stack((np.std(centers, axis=1) / 3, sensitive(patches)), axis=1),
            ((np.delete(patches, 4, axis=1) - 127.5) / 128.0),
        )
    ).astype(np.float32)
    return x, idx, pred


def stack_logits(method, x, parameters):
    if method == "local":
        return x[:, 0] * 6
    if method == "linear":
        return x @ parameters["coef"] + parameters["bias"]
    if method == "mlp":
        for layer in range(3):
            x = x @ parameters[f"W{layer}"] + parameters[f"b{layer}"]
            if layer != 2:
                x = np.maximum(x, 0)
        return x[:, 0]
    raise ValueError("unknown stack")


def train(root, s):
    meta = read(root / "qa/refit/manifest.json")
    archive = root / "voting" / f"train{s}/manifest.json"
    if (
        meta["training"] != digest(root / "train/manifest.json")
        or meta["offset"] < read(archive)["glyphs"]
        or meta["offset"]
        != read(root / f"proxy{24 if s == 128 else s}.json")["count"]
        + len(read(root / "qa/train/manifest.json")["rows"])
        or read(archive)["training"] != meta["training"]
        or read(root / f"voting/pixel{s}.json")["dataset"] != digest(archive)
        or meta["rows"] != read(root / "train/manifest.json")["rows"][meta["offset"] :]
    ):
        raise ValueError("incompatible classifier partition")
    path = root / "voting" / f"combine{s}.npz"
    if path.exists():
        raise FileExistsError(path)
    net = load_net(root, s)
    rows, ref, tiles = candidates(root, "refit")
    raw = ref.images(256)
    teachers = ref.images(s)
    pieces = []
    for i in range(0, len(rows), 96):
        g = slice(i, i + 96)
        x, idx, _ = features(raw[g], [t[g] for t in tiles[s]], s, root, net)
        truth = teachers[g]
        y = truth[idx] >= 128
        # Sensitivity to flipping this pixel depends only on its neighbours.
        weight = 1.0 + sensitive(windows(truth, idx)).astype(np.float32)
        pieces.append((x, y, weight))
    x, y, weight = [np.concatenate(t) for t in zip(*pieces, strict=True)]
    print(
        "reserved training",
        s,
        len(rows),
        "sites",
        len(y),
        "features",
        x.shape[1],
        flush=True,
    )
    linear = LogisticRegression(C=0.2, solver="lbfgs", max_iter=300, tol=1e-7)
    linear.fit(x, y, sample_weight=weight)
    mlp = MLPClassifier(
        hidden_layer_sizes=(32, 16),
        alpha=0.02,
        batch_size=512,
        learning_rate_init=0.003,
        random_state=14331 + s,
    )
    for i in range(14):
        mlp.partial_fit(x, y, classes=np.array([False, True]), sample_weight=weight)
    params = {
        **parameters(mlp),
        "coef": linear.coef_[0].astype(np.float32),
        "bias": linear.intercept_.astype(np.float32),
    }
    for name, model in [("linear", linear), ("mlp", mlp)]:
        p = expit(stack_logits(name, x[:256], params))
        np.testing.assert_allclose(p, model.predict_proba(x[:256])[:, 1], atol=2e-6)
    np.savez(path, **params)
    save_json(
        path.with_suffix(".json"),
        {
            "size": s,
            "model": digest(path),
            "inputs": inputs(root, s),
            "training": digest(root / "qa/refit/manifest.json"),
            "glyphs": len(rows),
            "sites": len(y),
            "features": x.shape[1],
        },
    )


def stacked(root, raw, tiles, s, methods):
    file = root / "voting" / f"combine{s}.npz"
    meta = read(file.with_suffix(".json"))
    if (
        digest(file) != meta["model"]
        or meta["inputs"] != inputs(root, s)
        or s != meta["size"]
    ):
        raise ValueError("changed pixel calibration")
    with np.load(file, allow_pickle=False) as data:
        params = dict(data)
    net = load_net(root, s)
    result = {m: [] for m in methods}
    for i in range(0, len(raw), 96):
        g = slice(i, i + 96)
        x, idx, base = features(raw[g], [t[g] for t in tiles], s, root, net)
        for m, blocks in result.items():
            pred = base.copy()
            pred[idx] = stack_logits(m, x, params)
            blocks.append(pred.clip(-15, 15))
    return {m: np.concatenate(pieces) for m, pieces in result.items()}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("size", type=int, choices=CONTEXT)
    a = p.parse_args()
    train(a.root, a.size)
