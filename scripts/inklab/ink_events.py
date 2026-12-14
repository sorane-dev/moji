"""A local decomposition of the Euler integral of a printed CJK glyph.

A pixel is a *closed* square. Diagonal black contact counts. For a sweep in
raster order the intersection of the new square with earlier ink lies on
the top and left edges, including corners. It has zero, one or two pieces.
A positive event is a new component. A negative event is either a merger or
a counter opening. Use both signs separately, averaged over the threshold.
All coordinates in the returned images are in the original em square.
"""

import argparse
import json
from pathlib import Path
import time

import numpy as np

from metrics import topology
from role_data import Lexicon, Pieces, make_index, indicator, linear
from sources import ROOT, hash_of

GRID = 8


def orient(img, k, inverse=False):
    if not inverse and k & 4:
        img = img.swapaxes(-1, -2)
    if k & 1:
        img = img[..., ::-1]
    if k & 2:
        img = img[..., ::-1, :]
    if inverse and k & 4:
        img = img.swapaxes(-1, -2)
    return img


def events(raster):
    """Top neighbor, NW/W group, NE. The top joins both corner contacts."""
    z = np.pad(raster, [(0, 0)] * (raster.ndim - 2) + [(1, 0), (1, 1)])
    center = z[..., 1:, 1:-1]
    top = z[..., :-1, 1:-1]
    west = np.maximum(z[..., :-1, :-2], z[..., 1:, :-2])
    east = z[..., :-1, 2:]
    maximum = np.maximum(np.maximum(top, west), east)
    split = np.minimum(np.minimum(center, west), east)
    plus = np.maximum(center, maximum) - maximum
    minus = np.maximum(top, split) - top
    return plus, minus


def curves(a):
    plus, minus = events(a)
    return np.cumsum(plus.sum(-1) - minus.sum(-1), axis=-1)


def descriptor(ink):
    # Keep only well-supported intervals, avoiding the tails of antialiasing.
    layers = []
    a = (ink.clip(51, 204) - np.uint8(51)).astype(np.int16)
    for k in range(8):
        x = orient(a, k)
        pair = events(x)
        planes = np.stack([orient(m, k, True) for m in pair], -3)
        m = a.shape[-1] // GRID
        b = (
            planes.reshape(*a.shape[:-2], 2, GRID, m, GRID, m)
            .sum((-3, -1), dtype=np.int32)
            .astype(np.float32)
            / 153
        )
        layers.append(b)
    return np.stack(layers, -4)


def structure(a):
    return np.array([topology(a >= v) for v in (100, 128, 156)], np.float32)


def check():
    # Compare the integral with a literal sum over levels; compare EVERY
    # truncated sweep to a separate connected-component implementation.
    rng = np.random.default_rng(241314)

    def euler(a):
        b, c = topology(a)
        return b - c

    for image in (
        rng.integers(0, 6, (14, 11), dtype=np.uint8),
        np.eye(6, dtype=np.uint8),
        np.array([[3, 3, 0, 0], [3, 0, 3, 0], [3, 3, 3, 0], [3, 0, 3, 0]], np.uint8),
    ):
        for k in range(8):
            a = orient(image, k)
            ref = [sum(euler(a[:h] >= t) for t in range(1, 6)) for h in range(1, len(a) + 1)]
            np.testing.assert_array_equal(curves(a.astype(np.int16)), ref)
            np.testing.assert_array_equal(orient(a, k, True), image)
    a = rng.integers(0, 256, (6, 128, 128), dtype=np.uint8)
    b = descriptor(a).sum((-1, -2))
    c = b[:, :, 0] - b[:, :, 1]
    np.testing.assert_allclose(c, np.repeat(c[:, :1], 8, axis=1), atol=0.001)


def train(root):
    t = time.monotonic()
    check()
    dest = root / "role-events"
    dest.mkdir(exist_ok=True)
    bank = Lexicon(root)
    data = Pieces(root)
    rows = data.rows["train"]
    labels, index, z, count = make_index(rows)
    assert index == bank.index and np.array_equal(count, bank.count)
    assert hash_of(data.folder / "ids.json") == bank.meta["origin"]
    loc = np.asarray([data.index[c] for c, q, j in rows])
    y = np.empty((len(loc), 2, 8, 2, GRID, GRID), dtype=np.float32)
    n = np.empty((len(loc), 2, 3, 2), dtype=np.float32)
    for i in range(0, len(loc), 24):
        sl = slice(i, i + 24)
        cell = np.stack([v[loc[sl], :, :, 0] for v in data.source], 1)
        y[sl] = descriptor(cell)
        n[sl] = np.stack([structure(img) for img in cell.reshape(-1, 128, 128)]).reshape(
            -1, 2, 3, 2
        )
        if not i % 1200:
            print("inks", i, len(loc), round(time.monotonic() - t, 2), flush=True)
    p = len(labels)
    x = indicator(z, p)
    # The number of islands and counters should be nearly additive for
    # separated components. Penalize those counts much less than positions.
    sh = linear(x, 0.08)
    solve = linear(x, bank.meta["ridge"])
    effects = np.empty((p, *y.shape[1:]), np.float32)
    for k in range(2):
        for j in range(8):
            effects[:, k, j] = solve(x.T @ y[:, k, j].reshape(len(y), -1)).reshape(p, 2, GRID, GRID)
    number = sh(x.T @ n.reshape(len(n), -1)).reshape(p, 2, 3, 2)
    discrepancy = (n - number[z].sum(1)) ** 2
    variance = (x.T @ discrepancy.reshape(len(y), -1)).reshape(p, 2, 3, 2) / count[
        :, None, None, None
    ]
    np.savez_compressed(
        dest / "table.npz",
        effects=effects.astype("float16"),
        number=number.astype("float32"),
        spread=np.sqrt(variance).astype("float32"),
    )
    info = dict(
        version=hash_of(dest / "table.npz"),
        lexicon=bank.version,
        n=len(y),
        counts_ridge=0.08,
        ridge=bank.meta["ridge"],
    )
    (dest / "config.json").write_text(json.dumps(info, indent=1) + "\n")
    print(info, round(time.monotonic() - t, 2), flush=True)


class Events:
    def __init__(self, root, lex):
        folder = root / "role-events"
        info = json.loads((folder / "config.json").read_text())
        if info["lexicon"] != lex.version:
            raise ValueError("役割の版を確認してください")
        self.lex = lex
        self.version = info["version"]
        with np.load(folder / "table.npz") as f:
            self.y = f["effects"]
            self.n = f["number"]
            self.std = f["spread"]

    def predict(self, formulas, k):
        z = np.asarray([self.lex.ids(q) for q in formulas])
        effects = self.y[z, k].astype("float32").sum(1)
        return effects, self.n[z, k].sum(1), self.std[z[:, 1:], k].mean(1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    train(**vars(p.parse_args()))
