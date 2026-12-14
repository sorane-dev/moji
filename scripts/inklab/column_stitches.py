"""A vocabulary for boundaries, learned from undivided manuscript columns.

The seam of two sequences sharing the same pair of transcribed letters
need not be the same. Label only the presence of a crossing automatically.
Induce local alternatives from continuous strips on the training split.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from column_bank import load
from columns import open_split, SPLITS
from sources import ROOT, hash_of

cv2.setNumThreads(1)
TAPER = np.array([0.12, 0.33, 0.72, 0.96, 0.96, 0.72, 0.33, 0.12], np.float32)[:, None]
WEIGHT = (TAPER + 0.35) ** 0.5
K = 64


def vector(x):
    return np.ascontiguousarray((x * WEIGHT).reshape(len(x), -1))


def vocabulary(crops, links, seed):
    centers = []
    freq = []
    selected = np.empty(len(links), dtype="int32")
    cv2.setRNGSeed(seed)
    for c in [0, 1]:
        ids = np.flatnonzero(links == c)
        values = vector(crops[ids])
        _, ix, means = cv2.kmeans(
            values,
            K,
            None,
            (cv2.TERM_CRITERIA_MAX_ITER | cv2.TERM_CRITERIA_EPS, 60, 0.0003),
            1,
            cv2.KMEANS_PP_CENTERS,
        )
        ix = ix[:, 0]
        total = np.zeros((K, 8, 16), np.float64)
        np.add.at(total, ix, crops[ids])
        freq.append(np.bincount(ix, minlength=K))
        centers.append((total / freq[-1][:, None, None]).astype("float32"))
        selected[ids] = ix
    return np.stack(centers), np.stack(freq), selected


def locate(x, links, centers):
    nearest = np.zeros(len(x), np.int64)
    for c in [0, 1]:
        y = vector(centers[c])
        ids = np.flatnonzero(links == c)
        scores = vector(x[ids]) @ y.T - 0.5 * np.sum(y * y, 1)
        nearest[ids] = scores.argmax(1)
    return nearest


def merge(charts, tiles):
    n, k = tiles.shape[:2]
    assert charts.shape == (n, 16 * (k + 1), 16)
    out = charts.copy()
    for j in range(k):
        patch = out[:, (j + 1) * 16 - 4 : (j + 1) * 16 + 4]
        patch += TAPER * (tiles[:, j] - patch)
    return out


def build(root, seed):
    folder = root / "column-stitches"
    folder.mkdir(exist_ok=True, parents=True)
    tick = monotonic()
    data = json.loads((root / "column-bank/config.json").read_text())
    for split in SPLITS:
        tags = load(root, split)
        d = open_split(root, split)
        candidates = np.flatnonzero(tags["tags"][:, 0] >= 0)
        assert np.array_equal(tags["id"], d["id"])
        assert np.all(tags["id"][candidates, 0] == tags["id"][candidates + 1, 0])
        assert np.all(tags["id"][candidates, 3] + 1 == tags["id"][candidates + 1, 3])
        x = d["x"]
        centers_at = np.concatenate([x[candidates, -16:], x[candidates + 1, :16]], axis=1)
        patches = centers_at.reshape(-1, 8, 4, 16, 4).mean((2, 4), dtype=np.float32) / 255.0
        links = tags["tags"][candidates, 0]
        if split == "train":
            centers, counts, ids = vocabulary(patches, links, seed)
            np.savez(folder / "vocab.npz", centers=centers, counts=counts)
        else:
            ids = locate(patches, links, centers)
        np.savez_compressed(
            folder / (split + ".npz"),
            where=candidates,
            ids=ids,
            patches=np.rint(patches * 255.0).astype(np.uint8),
            cross=links,
        )
        print(
            split,
            len(ids),
            "MSE",
            float(np.square(centers[links, ids] - patches).mean()),
            "occurrences",
            np.quantile(counts, [0, 0.25, 0.5, 0.75, 1]),
            round(monotonic() - tick, 1),
            flush=True,
        )
        del x, patches, d, centers_at
    config = dict(
        k=K,
        seed=seed,
        bank=data["bank"],
        version=hash_of(folder / "vocab.npz"),
        sources={s: hash_of(folder / (s + ".npz")) for s in SPLITS},
    )
    (folder / "config.json").write_text(json.dumps(config, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--seed", type=int, default=336524)
    a = p.parse_args()
    build(**vars(a))
