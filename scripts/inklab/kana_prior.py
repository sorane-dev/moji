"""A weak letter-specific prior for solving the kana flow.

Regress a 32-square spatial distribution of ink on the *measurements* of a
letter, learned from training families. Match mass and first two axial moments
before fitting the residual in these canonical coordinates. No target or
support letter pixels are used at query time.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from kana_rules import TypeRules, weights, groups
from kana_data import PANEL, SEQUENCE, index
from sources import ROOT, hash_of


def scale(x):
    return np.stack([np.exp(x[..., 3]), np.exp(x[..., 4])], axis=-1)


def align(x, v, z):
    # Preserve the fraction of ink and re-establish moments of each axis.
    a = scale(z) / scale(v)
    shift = (z[1:3] - a * v[1:3]) * len(x) + (a - 1.0) * 0.5
    M = np.column_stack([np.diag(a), shift])
    y = cv2.warpAffine(
        x, M, (len(x), len(x)), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT
    )
    return y * (np.exp(z[0]) / max(1.0e-6, y.mean()))


def design(values, m, s):
    f = np.clip((values - m) / s, -4.0, 4.0)
    # Ridge in this basis shrinks poorly identified directions.
    return f * np.array([1.0, 0.35, 0.35, 0.45, 0.45, 1.0, 1.0, 1.0, 1.0, 1.0] + [0.4] * 16)


def fit(root):
    path = root / "kana"
    rules = TypeRules.load(root)
    measured = np.load(path / "measured.npy")
    images = np.load(path / "augment.npy", mmap_mode="r")[..., 0]
    n, t, p = images.shape[:3]
    names = PANEL["train"]
    assert t == len(names) and p == len(SEQUENCE)
    # Additional augmented impressions share their source's weight.
    w0 = np.tile(weights(names), n) / n
    sets = groups(names)
    ws = []
    for group in sets:
        w = w0.copy().reshape(n, -1)
        w[:, group] = 0
        ws.append(w.ravel() / w.sum())
    # Group-held-out selection uses only clean impressions as targets.
    reg = [0.025, 0.08, 0.25, 0.8, 2.5, 8.0, 1.0e6]
    results = np.zeros((len(reg), len(sets), p))
    fitted = []
    for j in range(p):
        x = images[:, :, j].reshape(-1, 128, 128).astype("float32") / 255.0
        v = measured[:, :, j].reshape(-1, 26)
        target = rules.mean[j]
        canonical = np.stack([align(a, b, target) for a, b in zip(x, v, strict=True)])
        y = canonical.reshape(-1, 32, 4, 32, 4).mean((2, 4)).reshape(n * t, -1)
        A = design(v, target, rules.scale[j])
        A = np.column_stack([np.ones(len(v)), A])
        norm = np.eye(A.shape[1])
        norm[0, 0] = 0

        def solve(w, r):
            left = A.T * w[None]
            return np.linalg.solve(left @ A + norm * r, left)

        for k, (g, w) in enumerate(zip(sets, ws, strict=True)):
            for m, r in enumerate(reg):
                pred = A[g] @ solve(w, r) @ y
                results[m, k, j] = np.mean(np.abs(pred - y[g])) / np.mean(y[g])
        fitted.append(np.stack([solve(w0, r) @ y for r in reg]))
        if j % 12 == 0:
            print(j, len(SEQUENCE), flush=True)
    avg = results.mean((1, 2))
    pick = int(np.argmin(avg))
    fit = np.stack(fitted)[:, pick].reshape(p, 27, 32, 32)
    np.savez_compressed(path / "prior.npz", basis=fit.astype("float32"))
    cfg = dict(
        sequence=SEQUENCE,
        rules=hash_of(path / "rules.npz"),
        measurements=hash_of(path / "measured.npy"),
        prior=hash_of(path / "prior.npz"),
        ridge=reg[pick],
        loss=avg.tolist(),
        values=reg,
        families=len(sets),
    )
    (path / "prior.json").write_text(json.dumps(cfg, indent=1, ensure_ascii=False) + "\n")
    print(cfg, flush=True)


class Prior:
    def __init__(self, root, rules):
        path = root / "kana"
        self.rules = rules
        cfg = json.loads((path / "prior.json").read_text())
        self.version = hash_of(path / "prior.npz")
        if (
            cfg["rules"] != hash_of(path / "rules.npz")
            or cfg["sequence"] != SEQUENCE
            or self.version != cfg["prior"]
        ):
            raise ValueError("かなの密度分布と書風モデルの組を確認してください")
        with np.load(path / "prior.npz") as f:
            self.basis = f["basis"]

    def __call__(self, chars, values, mean=False):
        y = index(chars)
        m = self.rules.mean[y]
        f = design(values, m, self.rules.scale[y])
        if mean:
            f *= 0
        z = np.column_stack([np.ones(len(f)), f])
        field = np.einsum("nf,nfij->nij", z, self.basis[y]).clip(0.0, 1.0)
        return (
            np.stack([align(x, v, w) for x, v, w in zip(field, m, values, strict=True)])
            .clip(0.0, 1.0)
            .astype("float32")
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    fit(ap.parse_args().root)
