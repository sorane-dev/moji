"""Physically labeled variations, strictly of the training cuts.

Recompute every target property after perturbation. Mild changes of slant,
dimensions and edge weight keep the style coordinates continuous locally.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from kana_data import read, properties, positions
from print_data import distance
from sources import ROOT, hash_of


def variant(image, rng):
    # Size, slant and position are in fractions of an em. Avoid clipping
    # on thin, tall glyphs by resampling the transform at their bounding box.
    rows, cols = np.nonzero(image >= 128)
    corners = np.array([[x, y] for x in (cols.min(), cols.max()) for y in (rows.min(), rows.max())])
    d = distance(image)
    for _ in range(12):
        dx, dy = rng.normal(0.0, 1.8, 2)
        scale = rng.normal(0.0, 0.037)
        a, b = rng.normal(0.0, 0.035, 2) + 1 + scale
        c, e = rng.normal(0.0, 0.025, 2)
        M = np.array([[a, c], [e, b]])
        offset = np.array([63.5 + dx, 63.5 + dy]) - M @ np.full(2, 63.5)
        xy = corners @ M.T + offset
        if xy.min() >= 1.5 and xy.max() <= 125.5:
            break
    else:
        M = np.eye(2)
        offset = np.zeros(2)
    # Permit signed changes in width, while keeping the perturbation
    # modest relative to the thickness of delicate verticals.
    edge = rng.normal(0.12, 0.38)
    edge = np.clip(edge, -0.30, 0.94)
    if edge:
        v, u = np.gradient(d)
        bias = rng.uniform(-0.23, 0.23) * (u * u - v * v) / (0.25 + u * u + v * v)
        d = d + edge + bias
    m = np.column_stack([M, offset])
    n = cv2.warpAffine(d, m, (128, 128), flags=cv2.INTER_LINEAR, borderValue=-6)
    return np.rint(np.clip(n + 0.5, 0, 1) * 255).astype(np.uint8)


def build(root, count=4, seed=182006):
    folder = root / "kana"
    rng = np.random.default_rng(seed)
    base = read(root)[positions("train")]
    items = []
    ink = np.empty((count, *base.shape, 2), np.uint8)
    for j in range(count):
        x = ink[j].reshape(-1, 128, 128, 2)
        for k, origin in enumerate(base.reshape(-1, 128, 128)):
            a = variant(origin, rng) if j else origin
            x[k, :, :, 0] = a
            x[k, :, :, 1] = (128 + np.rint(distance(a) * 20).clip(-127, 127)).astype(np.uint8)
        f = properties(ink[j, ..., 0])
        if j == 0:
            assert np.allclose(
                f, np.load(folder / "properties.npy")[positions("train")], atol=2.0e-5
            )
        print(j, f[..., 0].mean(), f.std((0, 1))[:6], flush=True)
        items.append(f)
    np.save(folder / "augment.npy", ink)
    np.save(folder / "measured.npy", np.stack(items))
    (folder / "augment.json").write_text(
        json.dumps(
            dict(
                count=count,
                seed=seed,
                sha=hash_of(folder / "augment.npy"),
                coordinates=hash_of(folder / "measured.npy"),
                base=hash_of(folder / "ink.npy"),
            )
        )
        + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    build(**vars(p.parse_args()))
