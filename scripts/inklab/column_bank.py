"""A small vocabulary of allographs, advances, ink amounts and connections.

The slots are induced with the training rows alone. A slot does not certify a
particular historical jibo. The labels supplied with these books transcribe
characters, and do not identify jibo or scribes.
"""

import argparse
import json
from pathlib import Path
from hashlib import sha256

import numpy as np
from archive import ROOT
from columns import SPLITS, open_split
from modes import shrink, bisect
from score_kuzu import bridge_one

# Unit width is the normalized 64-pixel square. Steps are spaced in log units.
PITCH = np.arange(-8, 8, dtype="float32") * 0.108 + np.log(0.86)
AMOUNT = np.arange(-5, 6, dtype="float32") * 0.145 + np.log(0.165)
GROUPS = 48
FACTOR = (2, GROUPS, len(PITCH), len(AMOUNT))


def per_character(x, y, seed, vocab):
    counts = np.zeros((vocab + 1, GROUPS), np.int32)
    total = np.zeros((*counts.shape, 16, 16), np.float32)
    groups = np.zeros(len(y), "int32")
    for letter in np.unique(y):
        ids = np.flatnonzero(y == letter)
        for g, r in enumerate(bisect(x[ids], int(seed + letter), min_group=10)):
            selected = ids[r]
            total[letter, g] = x[selected].sum(0)
            counts[letter, g] = len(r)
            groups[selected] = g
    return groups, total, counts


def assign(ink, y, means, counts):
    out = np.zeros(len(y), np.int32)
    for label in np.unique(y):
        ids = np.flatnonzero(y == label)
        g = counts[label] > 0
        if not g.any():
            continue

        def norm(v):
            a = v.reshape(len(v), -1)
            return a / (0.09 + np.square(a).mean(1, keepdims=True) ** 0.5)

        x = norm(ink[ids])
        z = norm(means[label, g])
        out[ids] = (x @ z.T - 0.5 * (z * z).sum(1)).argmax(1)
    return out


def connections(tiles, ident):
    last = ident[:, 3] == ident[:, 4] - 1
    edges = np.flatnonzero(~last)
    out = np.full((len(tiles), 3), -1, np.int32)
    for k in edges:
        strip = np.vstack([tiles[k, -12:], tiles[k + 1, :13]])
        out[k] = [bridge_one(strip, 12, span, th) for span, th in ((9, 128), (12, 128), (9, 96))]
    return out


def global_features(x, metrics, ident):
    links = connections(x, ident)
    ink = x.mean((1, 2)) / 255
    amount = np.log(ink.clip(0.004, 1))
    height = np.log(metrics[:, 2] / 64)

    def nearest(axis, v):
        return np.abs(axis[None, :] - v[:, None]).argmin(1).astype("int32")

    return links, nearest(PITCH, height), nearest(AMOUNT, amount)


def describe(means, count, y, tags, codes, entry=None):
    # Geometry attached to alternative forms. Do not feed a complete held
    # out glyph or held out measurement to synthesis.
    keys = np.column_stack((y, tags[:, 1]))
    mass = means.mean((2, 3))

    def fraction(a):
        vals = a.sum((2, 3))
        return np.log((vals + 0.001) / (means.sum((2, 3)) + 0.001))

    xx = np.linspace(-1.0, 1.0, 16)[None, None, None, :]
    yy = xx.transpose(0, 1, 3, 2)

    def center(u):
        return (means * u).sum((2, 3)) / (0.01 + means.sum((2, 3)))

    def hist(values):
        v = np.zeros_like(mass)
        np.add.at(v, tuple(keys.T), values)
        return v

    def avg(values):
        return hist(values) / np.maximum(count, 1)

    start = np.r_[-1, tags[:-1, 0]] if entry is None else entry
    end = tags[:, 0]

    def link(v):
        return (hist(v == 1) + 0.7) / (hist(v != -1) + 2)

    z = np.stack(
        [
            mass,
            center(xx),
            center(yy),
            center(xx**2),
            center(yy**2),
            center(xx * yy),
            fraction(means[:, :, :3]),
            fraction(means[:, :, -3:]),
            avg(PITCH[tags[:, 2]]),
            avg(AMOUNT[tags[:, 3]]),
            link(start),
            link(end),
        ],
        2,
    )
    present = z[count > 0]
    return np.where(
        (count > 0)[:, :, None], (z - present.mean(0)) / present.std(0).clip(0.001), 0
    ).astype("float32")


def build(root, seed=181001):
    folder = root / "column-bank"
    folder.mkdir(exist_ok=True)
    cfg = json.loads((root / "columns/config.json").read_text())
    codes = cfg["classes"]
    check = sha256((cfg["key"] + str(seed)).encode())
    for split in SPLITS:
        data = open_split(root, split)
        x = data["x"]
        ident = data["id"]
        y = data["y"]
        sketch = shrink(x)
        if split == "train":
            groups, total, count = per_character(sketch, y, seed, len(codes))
            means = (total / np.maximum(1, count[:, :, None, None])).astype("float32")
        else:
            groups = assign(sketch, y, means, count)
        prob, heights, density = global_features(x, data["metrics"], ident)
        tags = np.stack([prob[:, 0], groups, heights, density], axis=1)
        check.update(tags.tobytes())
        if split == "train":
            features = describe(means, count, y, tags, codes)
            np.savez_compressed(folder / "bank.npz", features=features, avg=means, count=count)
            np.save(folder / "total.npy", total)
            print(
                "vocab",
                len(codes),
                "seen",
                int((count[:, 0] > 0).sum()),
                "groups",
                int((count > 0).sum()),
                flush=True,
            )
        np.savez(
            folder / (split + ".npz"),
            tags=tags,
            b=data["b"],
            y=y,
            id=ident,
            novel=data["novel"],
            links=prob,
        )
        valid = prob[:, 0] != -1
        print(
            split,
            len(tags),
            "crossing",
            prob[valid].mean(0),
            "unknown labels",
            int((count[y, 0] == 0).sum()),
            "means",
            np.exp(PITCH[heights]).mean(),
            np.exp(AMOUNT[density]).mean(),
            flush=True,
        )
        del x, data, sketch
    cfg.update(seed=seed, bank=check.hexdigest(), factor=list(FACTOR))
    (folder / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")


def load(root, split):
    if split not in SPLITS:
        raise ValueError(split)
    with np.load(root / f"column-bank/{split}.npz") as z:
        return dict(z)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    build(**vars(p.parse_args()))
