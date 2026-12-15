"""A training-only dictionary of deformations of free terminal paths.

No KAGE outlines, Unicode features, or family identifiers enter the network.
The same split is used for each cut, including all reserved families.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np

from sources import ROOT, hash_of
from tip_arcs import SAMPLES
from tip_harvest import FAMILIES, STYLE, open_data
from tip_labels import LABELS

DIMS = 40
REF_MAX = 48
BAND = 200.0
EXTRAS = 128


def scaffold(width, depth):
    """Two seam anchors and the same neutral arch for *every* class."""
    t = np.linspace(0, 1, SAMPLES, dtype=np.float32)
    u = np.sin(np.pi * t)
    u[-1] = 0.0
    return np.stack([depth[..., None] * u, width[..., None] * (0.5 - t)], -1)


def encode(points, features):
    base = scaffold(features[:, 3], features[:, 2])
    r = (points - base) / BAND
    # Keep the seam exactly fixed.
    assert abs(r[:, (0, -1)]).max() < 0.002
    r[:, (0, -1)] = 0.0
    return r.reshape(len(r), -1)


def format_query(feat, kind):
    angle = feat[:, 4:]
    width = feat[:, 3:4]
    locations = feat[:, :2]
    v = np.c_[
        np.eye(4, dtype=np.float32)[kind],
        (locations - 500.0) / 280.0,
        (feat[:, 2] - 165.0) / 42.0,
        (width - 58.0) / 34.0,
        (angle[:, ::2] - 1) * 3.0,
        angle[:, 1::2] * 1.8,
        np.log(np.maximum(width, 1.0) / 58.0) * 2,
        (angle[:, 1] - angle[:, 3]) * 3.0,
        (locations[:, 1] < 125).astype(np.float32),
        (locations[:, 1] > 875).astype(np.float32),
    ]
    assert v.shape == (len(kind), 16)
    return v.astype("float32").clip(-5.0, 5.0)


def dictionary(arc, dims=DIMS):
    n = len(arc)
    u = arc.mean(0, dtype=np.float64).astype(np.float32)
    cov = arc.T @ arc / n - u[:, None] * u[None, :]
    vals, basis = np.linalg.eigh(cov.astype(np.float64))
    scale = np.sqrt(np.maximum(1.0e-5, vals[::-1][:dims])).astype("float32")
    pc = basis[:, ::-1][:, :dims].T.copy().astype(np.float32)
    pc[:, [0, 1, -2, -1]] = 0
    print("retained", 1.0 - abs(vals[:-dims]).sum() / vals.sum(), scale[[0, 2, 5, 10, 20, 30, -1]])
    return u, pc, scale


def build(root):
    folder = root / "nibs"
    rng = np.random.default_rng(27)
    extra = rng.choice([ord(c) for c, v in LABELS.items() if v == 0], EXTRAS, replace=False)
    shapes = []
    stamps = {}
    pool = []
    for i, name in enumerate(FAMILIES):
        d, meta = open_data(root, i)
        tags = d["row"]
        assert all(LABELS[chr(q)] == s for q, s in tags[:, :2])
        stamps[name] = meta
        split = np.where(np.isin(tags[:, 0], extra), 5, tags[:, 1])
        tags = np.column_stack((np.full(len(tags), i), tags[:, 0], split, tags[:, 2:])).astype(
            np.int32
        )
        shapes.append(tags)
        pool.append(encode(d["target"], d["feat"]))
    tags = np.concatenate(shapes)
    p = np.concatenate(pool)
    train = (tags[:, 2] == 0) & ~np.array(STYLE)[tags[:, 0]]
    print("training", int(train.sum()), "of", len(tags))
    mean, basis, scale = dictionary(p[train])
    code = (p - mean) @ basis.T
    e = code @ basis + mean - p
    d = np.linalg.norm(e.reshape(len(e), SAMPLES, 2), axis=-1) * BAND
    mask = ~train
    print(
        "curve error train",
        round(d[train].mean().item(), 3),
        "other",
        round(d[mask].mean().item(), 3),
    )
    keys = folder / "basis.npz"
    np.savez(keys, mean=mean, basis=basis, scale=scale, code=code, extra=extra, tags=tags)
    doc = {"sha256": hash_of(keys), "sets": stamps, "n": len(tags), "train": int(train.sum())}
    (folder / "matrix.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")


class Matrix:
    def __init__(self, root):
        self.folder = root / "nibs"
        self.info = json.loads((self.folder / "matrix.json").read_text())
        self.stamp = hash_of(self.folder / "matrix.json")
        file = self.folder / "basis.npz"
        assert self.info["sha256"] == hash_of(file)
        with np.load(file) as f:
            self.__dict__.update(dict(f))

    def restore(self, z, feat):
        y = (z @ self.basis + self.mean).reshape(-1, SAMPLES, 2) * BAND
        return y + scaffold(feat[:, 3], feat[:, 2])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    build(p.parse_args().root)
