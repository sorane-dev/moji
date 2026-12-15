"""Fit enclosed white independently of dark area and the width of the face.

The target is the log of enclosed area in a frame normalized by the second
moments of ink. This keeps a mere enlargement of a letter from being counted
as a wider opening. See touch_counter for a separate printed evaluation.
"""

from argparse import ArgumentParser
from pathlib import Path

import cv2
import numpy as np

from atlas_data import Data, signed_area
from kana_fit import FOLDER, KANA
from kana_data import PANEL, index, positions, properties, read, files
from kana_rules import weights, TypeRules
from panel_context import PLATES, read_json, write
from panel_estimate import averages, stats
from sources import ROOT, hash_of
from touch_counter import SIX, book, SIZE

FILE = "counter-model.json"
SCHEMES = ("mean", "predict", "loose", "joint", "direct", "size", "filled")


def normalized(a, props, side):
    z = np.log(np.maximum(a, 1.0) / side**2) - props[..., 3:5].sum(-1)
    return np.where(a >= 0.0008 * side**2, z, np.nan)


def enclosed(x):
    white = 1 - np.pad((x >= 128).astype("uint8"), 1)
    cv2.floodFill(white, None, (0, 0), 0, flags=4)
    return float(white.sum())


def build(root):
    data = Data(root)
    r = TypeRules.load(root)
    prior = weights(PANEL["train"])
    s = np.array(
        [
            [sum(max(0.0, signed_area(p)) for p in data.rings(i, j)) for j in range(len(KANA))]
            for i in range(len(prior))
        ]
    )
    z = normalized(s, data.measure, 128)
    # Exclude letters whose white is mostly open, or only a tiny incidental
    # region. Do not condition on the observed evaluation outline.
    keep = np.isfinite(z).sum(0) >= 0.85 * len(z)
    letters = "".join(np.array(list(KANA))[keep])
    x = z[:, keep]
    seen = np.isfinite(x)
    mu = (prior @ np.nan_to_num(x)) / (prior @ seen)
    y = np.where(seen, x - mu, 0.0)
    sigma = np.sqrt((prior @ y**2) / (prior @ seen)).clip(0.15, 0.68)
    bound = np.percentile(np.where(seen, x, mu), [5, 95], axis=0).T
    # A shared latent coordinate for the tendency to leave larger counters
    # even at fixed blackness, inertia and edge directions.
    span = ((y / sigma) * np.sqrt(prior[:, None])).T
    assert r.basis.shape[2] >= span.shape[1]
    np.set_printoptions(precision=3)
    meta = dict(
        letters=letters,
        means=mu.tolist(),
        scales=sigma.tolist(),
        envelope=bound.tolist(),
        variation=span.tolist(),
        floor=0.0008,
        train=PANEL["train"],
        rings=hash_of(root / "kana-atlas/rings.npz"),
        rules=hash_of(root / "kana/rules.npz"),
    )
    print(letters, len(letters), np.round(sigma, 3), flush=True)
    write(root / FOLDER / FILE, meta)


class Counters:
    def __init__(self, root):
        path = root / FOLDER / FILE
        self.token = hash_of(path)
        meta = self.meta = read_json(path)
        self.rule = r = TypeRules.load(root)
        self.letters = meta["letters"]
        self.mu = np.array(meta["means"])
        self.scale = np.array(meta["scales"])
        self.bounds = np.array(meta["envelope"])
        a = np.array(meta["variation"])
        self.latent = np.zeros((len(a), r.basis.shape[-1] + 1))
        self.latent[:, : a.shape[1]] = a
        self.latent[:, -1] = 0.62
        assert meta["rules"] == hash_of(root / "kana/rules.npz")
        assert meta["rings"] == hash_of(root / "kana-atlas/rings.npz")

    def forecast(self, letters, images, methods=SCHEMES):
        ids = index(letters)
        r = self.rule
        x = properties(images) if len(ids) else np.zeros((0, len(r.noise)))
        y = r.whiten(x, ids).ravel()
        a = np.pad(r.basis[ids].reshape(len(y), r.basis.shape[-1]), ((0, 0), (0, 1)))
        p = np.tile(1 / r.noise, len(ids))
        gram = np.eye(a.shape[1]) + (a.T * p) @ a
        rhs = a.T @ (p * y)
        theta = np.linalg.solve(gram, rhs)
        recorded = normalized(np.array([enclosed(q) for q in images]), x, 128)
        k = [i for i, c in enumerate(letters) if c in self.letters and np.isfinite(recorded[i])]
        used = np.asarray([self.letters.index(letters[i]) for i in k], int)
        b = (recorded[k] - self.mu[used]) / self.scale[used]
        u = self.latent[used]

        def apply(shift):
            estimate = self.mu + self.scale * shift
            return estimate.clip(self.bounds[:, 0] - 0.10, self.bounds[:, 1] + 0.10)

        result = {}
        for name in methods:
            if name == "mean":
                v = self.mu
            elif name == "predict":
                v = apply(self.latent @ theta)
            elif name == "size":
                v = apply(
                    self.latent @ np.linalg.solve(gram + (u.T @ u) * 2.5, rhs + 2.5 * u.T @ b)
                )
            elif name == "direct":
                v = apply(self.latent @ np.linalg.solve(np.eye(len(theta)) + u.T @ u, u.T @ b))
            elif name == "filled":
                # Median residual after the ordinary specimen regression.
                amount = np.median(b - u @ theta) if len(k) else 0.0
                v = apply(self.latent @ theta + 0.75 * amount)
            else:
                rate = {"loose": 0.35, "joint": 1.0}[name]
                v = apply(
                    self.latent @ np.linalg.solve(gram + rate * (u.T @ u), rhs + rate * (u.T @ b))
                )
            result[name] = dict(zip(self.letters, v.tolist(), strict=True))
        return result


def validate(root, split):
    model = Counters(root)
    labels = PANEL[split]
    src = files(root)
    raw = read(root)[positions(split)]
    assert set(SIX) <= set(model.letters)
    targets = np.stack([book(src[f], SIX) for f in labels])
    normalized_truth = normalized(
        targets[:, :, 0] * targets[:, :, 2] * SIZE**2, properties(raw[:, index(SIX)]), SIZE
    )
    result = dict(
        labels=labels,
        model=model.token,
        selected=SIX,
        scale=SIZE,
        refs=PLATES,
        values={},
        observations=np.isfinite(normalized_truth).sum(1).tolist(),
    )
    metrics = {m: [] for m in SCHEMES}
    for key, letters in PLATES.items():
        cases = [model.forecast(letters, x) for x in raw[:, index(letters)]]
        result["values"][key] = {}
        for method in SCHEMES:
            estimate = np.array([[q[method][c] for c in SIX] for q in cases])
            diff = estimate - normalized_truth
            s = averages(
                dict(
                    absolute=np.nanmean(abs(diff), 1),
                    signed=np.nanmean(diff, 1),
                    volume=np.nanmean(np.abs(np.exp(estimate) - np.exp(normalized_truth)), 1),
                ),
                labels,
            )
            result["values"][key][method] = {k: t.tolist() for k, t in s.items()}
            metrics[method].append(s)
    pooled = {
        name: {k: np.mean([t[k] for t in s], axis=0) for k in s[0]} for name, s in metrics.items()
    }
    result["rates"] = {k: stats(v) for k, v in pooled.items()}
    result["changes"] = {k: stats(v, pooled["predict"]) for k, v in pooled.items()}
    for m, y in pooled.items():
        print(split, m, np.round([v.mean() for v in y.values()], 5), flush=True)
    write(root / ("panel-" + split) / FILE, result)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--build", action="store_true")
    p.add_argument("--split", choices=["val", "test", "final"], nargs="+")
    a = p.parse_args()
    if a.build:
        build(a.root)
    for split in a.split or []:
        validate(a.root, split)
