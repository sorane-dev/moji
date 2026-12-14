"""Learn a lexicon of role effects from *whole training impressions only*.

Rows have exactly three active indicators: horizontal/vertical structure,
the left/top role, and the right/bottom role. The response is a field of
ink and signed distance. There is no mask or bounding box of either part.
The ridge fit is solved once. During training of a nonlinear decoder each
sample sees the exact solution it would have obtained with its row removed.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import time

import numpy as np
from scipy import sparse
from scipy.linalg import cho_factor, cho_solve

from pieces_data import ORIENT, Pieces, STYLES
from sources import ROOT, hash_of

GRID = 64


def keys(q):
    if len(q) != 3 or q[0] not in ORIENT:
        raise ValueError("左右か上下に二部品を置いてください")
    return q[0], q[0] + q[1] + "*", q[0] + "*" + q[2]


def make_index(rows):
    freq = Counter(k for _, q, _ in rows for k in keys(q))
    labels = sorted(freq)
    index = {k: i for i, k in enumerate(labels)}
    matrix = np.array([[index[k] for k in keys(q)] for _, q, _ in rows], np.int32)
    return labels, index, matrix, np.array([freq[k] for k in labels], np.int32)


def linear(x, ridge):
    n, p = x.shape
    gram = (x.T @ x).toarray()
    gram.flat[:: p + 1] += ridge
    solver = cho_factor(gram, lower=True, overwrite_a=True, check_finite=False)
    return lambda z: cho_solve(solver, z, check_finite=False)


def indicator(z, p):
    return sparse.csr_matrix(
        (np.ones(z.size), z.ravel(), np.arange(0, z.size + 1, 3)), shape=(len(z), p)
    )


def influence(solve, z, p):
    # Return only active entries of the influence function. These also
    # provide exact leverage (h) despite the many singleton categories.
    inv = solve(np.eye(p))
    gain = np.stack([sum(inv[z[:, i], z[:, j]] for j in range(3)) for i in range(3)], 1)
    h = gain.sum(1)
    if not (np.all(h > 0) and np.all(h < 1.0 - 1.0e-8)):
        raise ValueError("singular leave-one-out design")
    return gain / (1.0 - h[:, None])


def reduce(data, index):
    frames = []
    for style in range(2):
        ink = data.source[style][index]
        r = ink.reshape(len(ink), GRID, 2, GRID, 2, 2).mean((2, 4), dtype=np.float32)
        r[..., 0] *= 1.0 / 255.0
        r[..., 1] = (r[..., 1] - 128) / 96.0
        frames.append(r)
    return np.stack(frames, 1)


def fit(root, ridge=0.37):
    t = time.monotonic()
    folder = root / "role-data"
    folder.mkdir(exist_ok=True)
    data = Pieces(root)
    rows = data.rows["train"]
    labels, index, z, count = make_index(rows)
    p = len(labels)
    x = indicator(z, p)
    ids = np.array([data.index[c] for c, q, _ in rows])
    reg = np.array([1.0e-3 if len(s) == 1 else ridge for s in labels])
    solve = linear(x, reg)
    gain = influence(solve, z, p)
    print("solver", len(z), p, round(time.monotonic() - t, 2), flush=True)
    # Never read target letters outside the provided train split.
    y = np.empty((len(rows), 2, GRID, GRID, 2), np.float32)
    for j in range(0, len(y), 256):
        y[j : j + 256] = reduce(data, ids[j : j + 256])
    print("targets", y.shape, round(time.monotonic() - t, 2), flush=True)
    flat = y.reshape(len(y), -1)
    estimate = np.empty((p, flat.shape[1]), np.float32)
    for k in range(0, flat.shape[1], 1024):
        estimate[:, k : k + 1024] = solve(x.T @ flat[:, k : k + 1024])
        if k % 4096 == 0:
            print("columns", k, round(time.monotonic() - t, 2), flush=True)
    # Numeric leave-one-out audit on random response columns.
    a = flat[:, :9]
    jac = estimate[:, :9]
    errors = []
    for j in (7, 1648, 5520):
        ids0 = np.arange(len(y)) != j
        xm = x[ids0]
        answer = linear(xm, reg)(xm.T @ a[ids0])
        guess = jac[z[j]] - gain[j, :, None] * (a[j] - jac[z[j]].sum(0))
        errors.append(float(np.max(np.abs(guess - answer[z[j]]))))
    if max(errors) > 1.0e-4:
        raise ValueError("influence identity failed")
    print("exact exclusion errors", errors, flush=True)
    coef = estimate.reshape(p, 2, GRID, GRID, 2)
    np.savez(
        folder / "lexicon.npz",
        terms=np.asarray(labels),
        counts=count,
        effects=coef.astype(np.float16),
    )
    # For each active role add half the structure intercept. This does not
    # split the glyph in half spatially. Both contributions cover the full em.
    temp = folder / "excluded.partial"
    pack = np.lib.format.open_memmap(
        temp, "w+", dtype="float16", shape=(len(y), 2, 2, GRID, GRID, 2)
    )
    for j in range(0, len(y), 128):
        span = slice(j, j + 128)
        values = coef[z[span]]
        residual = y[span] - values.sum(1)
        corrected = (
            values - gain[span, :, None, None, None, None].astype(np.float32) * residual[:, None]
        )
        pack[span] = corrected[:, 1:] + 0.5 * corrected[:, :1]
    pack.flush()
    del pack
    temp.replace(folder / "excluded.npy")
    info = dict(
        terms=len(labels),
        count=len(rows),
        ridge=ridge,
        styles=STYLES,
        grid=GRID,
        origin=hash_of(data.folder / "ids.json"),
        errors=errors,
        sha=hash_of(folder / "lexicon.npz"),
        splits={},
    )
    for split, part in data.rows.items():
        k = np.array(
            [
                [count[index[v]] - (split == "train") if v in index else 0 for v in keys(q)[1:]]
                for c, q, _ in part
            ]
        )
        info["splits"][split] = {str(s): int((k.min(1) >= s).sum()) for s in [0, 1, 2, 5, 10, 20]}
    print("done", info, round(time.monotonic() - t, 2), flush=True)
    (folder / "config.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")


class Lexicon:
    def __init__(self, root=ROOT, folder="role-data"):
        base = root / folder
        self.meta = json.loads((base / "config.json").read_text())
        with np.load(base / "lexicon.npz") as f:
            self.index = {str(k): i for i, k in enumerate(f["terms"])}
            self.count = f["counts"]
            self.effects = f["effects"]
        self.version = self.meta["sha"]

    def support(self, formula):
        return [int(self.count[self.index[v]]) if v in self.index else 0 for v in keys(formula)[1:]]

    def ids(self, formula):
        a, b, c = keys(formula)
        for v in (b, c):
            if v not in self.index:
                raise ValueError(
                    f"{v.replace('*', '□')} が訓練にありません。部品画像を使う「組む」で試せます。"
                )
        return self.index[a], self.index[b], self.index[c]

    def role(self, formulas):
        z = np.array([self.ids(q) for q in formulas])
        main = self.effects[z].astype(np.float32)
        return main[:, 1:] + 0.5 * main[:, :1], self.count[z[:, 1:]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--ridge", type=float, default=0.37)
    fit(**vars(parser.parse_args()))
