"""Optical measures of each learned part, in its role and on its own.

For the predictors, each row of the catalogue is subtracted from every
occurrence of its parts. This includes *other* roles in a repeated
composition. The segmentation and quality weights themselves are
unsupervised estimates on the training set, not held-out target labels.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from ids_tree import OPS, parse
from pieces_data import STYLES
from tree_data import Corpus
from tree_ridge import Vocabulary
from sources import ROOT, hash_of

SIDE = 64
BINS = 8
SLOTS = 3


def measures(ink):
    a = ink.astype(np.float32) / 255.0
    n = len(a)
    axis = np.arange(SIDE, dtype=np.float32) + 0.5
    total = a.sum((1, 2))
    dims = []
    features = []
    for b in (a, a.swapaxes(1, 2)):
        profile = b.sum(1)
        mass = profile.cumsum(1) / np.maximum(total[:, None], 0.01)
        # Evaluate the two margins and the optical center on each axis.
        start = (mass < 0.009).sum(1).clip(0, SIDE - 1)
        stop = 1 + (mass < 0.991).sum(1).clip(0, SIDE - 1)
        length = (stop - start).clip(1, SIDE)
        center = (profile @ axis) / np.maximum(0.01, total)
        dims.append(np.stack([start, stop, center], 1) / SIDE)
        segment = (
            ((axis[None] - start[:, None]) * BINS / length[:, None]).astype(int).clip(0, BINS - 1)
        )
        row = np.arange(n)[:, None] * BINS
        black = profile / np.maximum(total[:, None], 0.01)
        # Total variation through alpha coverage approximates foreground crossings.
        cross = np.abs(np.diff(b, axis=1, prepend=np.float32(0), append=np.float32(0))).sum(1) * 0.5
        white = np.maximum(profile, 0.0) / SIDE

        def bins(x):
            return np.bincount(
                (row + segment).ravel(), weights=x.ravel(), minlength=n * BINS
            ).reshape(n, -1)

        density = cross.sum(1) / length
        features.extend(
            [
                np.column_stack([density, cross.max(1), white.max(1), np.std(cross, 1)]),
                bins(black),
                bins(cross) / np.maximum(cross.sum(1, keepdims=True), 0.01),
            ]
        )
    coords = np.stack(dims, 2).reshape(n, -1)
    span = coords[:, 2:4] - coords[:, :2]
    scale = total / SIDE**2
    darkness = scale / np.maximum(span.prod(1), 0.01)
    feature = np.concatenate([coords, span, np.column_stack([scale, darkness]), *features], 1)
    return np.where((total > 1.0)[:, None], feature, 0.0).astype(np.float32)


def meters(a, batch=192):
    return np.concatenate([measures(a[i : i + batch]) for i in range(0, len(a), batch)], 0)


def styles(root, cut, c, v):
    s = STYLES.index(cut)
    folder = root / "loop-data" / cut
    with np.load(folder / "records.npz") as z:
        t = z["links"]
        same = z["examples"]
        occurs = z["occurs"]
        certainty = z["confidence"]
        opacity = z["ink"]
    with np.load(folder / "context.npz") as z:
        trust = z["weight"].astype(np.float64)
    full = np.load(folder / "mask.npy", mmap_mode="r")
    n = len(t)
    signatures = meters(full.reshape(-1, SIDE, SIDE)).reshape(n, SLOTS, -1)
    width = signatures.shape[-1]
    Y = signatures
    d = (t > 0) & (opacity > 0)
    trust *= d
    mask = (
        full.reshape(n, SLOTS, BINS, SIDE // BINS, BINS, SIDE // BINS).mean(
            (3, 5), dtype=np.float32
        )
        / 255.0
    )
    # Terms for a role-conditioned prior and a prior across usages of the
    # same symbol. Exclude all occurrences in the current composition.
    keys = sorted(v.peers)
    lexical = {x: j + 1 for j, x in enumerate(keys)}
    shared = np.zeros(len(v.entries), np.int32)
    for j, key in enumerate(v.entries):
        if key and len(key) == 3:
            shared[j] = lexical[key[2]]
    meanings = shared[t]
    aliases = np.array([-1] + [v.known(parse(x)) for x in keys])
    present = aliases >= 0
    real = c.ink("train")
    whole = np.zeros((len(aliases), width), np.float32)
    ix = aliases[present]
    whole[present] = meters(
        np.rint(real[ix, s, :, :, 0].reshape(-1, SIDE, 2, SIDE, 2).mean((2, 4))).astype("uint8")
    )
    present = present & (whole[:, 8] > 0.0001)
    standalone = np.concatenate([whole, present[:, None]], 1)
    single = standalone[meanings]
    single[aliases[meanings] == np.arange(n)[:, None]] = 0

    def pool(index, size):
        sums = np.zeros((size, width), np.float64)
        nums = np.zeros(size, np.float64)
        y = trust[:, :, None] * Y
        np.add.at(sums, index, y)
        np.add.at(nums, index, trust)
        return sums, nums

    own, ow = pool(t, len(v.entries))
    cross, cw = pool(meanings, len(aliases))

    def average(x, w):
        good = w > 1.0e-5
        a = x / np.maximum(w[..., None], 0.00001)
        count = np.log1p(w.clip(0))
        return np.concatenate([a * good[..., None], count[..., None]], -1).astype(np.float32)

    center = average(own, ow)
    peers = average(cross, cw)
    excluded = average(own[t] - trust[:, :, None] * Y, ow[t] - trust)
    other = cross[meanings] - own[t]
    weight = cw[meanings] - ow[t]
    # e.g. the left side of ⿰木木 must not reveal its right side.
    for j in range(SLOTS):
        for k in range(SLOTS):
            if j == k:
                continue
            overlap = (meanings[:, j] == meanings[:, k]) & (t[:, j] > 0)
            other[overlap, j] -= trust[overlap, k, None] * Y[overlap, k]
            weight[overlap, j] -= trust[overlap, k]
    different = average(other, weight)
    lookup = average(cross[shared] - own, cw[shared] - ow)
    high = same >= np.minimum(6, np.floor(0.25 * occurs) + 1)
    reliable = trust * (0.35 + 0.65 * high) * certainty
    # Coordinates x0 y0 x1 y1 cx cy area. Keep center-of-ink distinct
    # from the center of the bounding rectangle.
    truth = Y[:, :, [0, 1, 2, 3, 4, 5, 8]]
    group = np.array([OPS.index(q[0]) + 1 if q[0] in OPS else 0 for _, q, _ in v.records], np.int16)
    train = dict(
        same=excluded,
        different=different,
        single=single,
        tokens=t,
        head=group,
        truth=truth,
        light=mask.astype(np.float16),
        trust=reliable.astype(np.float32),
    )
    catalog = dict(
        same=center, other=lookup, any=peers, whole=standalone, words=np.array(["", *keys])
    )
    return train, catalog


def make(root):
    start = monotonic()
    c = Corpus(root)
    v = Vocabulary(c.rows["train"])
    f = root / "body-data"
    f.mkdir(parents=True, exist_ok=True)
    manifest = dict(table=c.version, sources={}, files={})
    for cut in STYLES:
        out, table = styles(root, cut, c, v)
        print(cut, out["same"].shape, len(out["same"]), round(monotonic() - start, 1), flush=True)
        manifest["sources"][cut] = hash_of(root / "loop-data" / cut / "context.json")
        for kind, data in [("train", out), ("catalog", table)]:
            path = f / (cut + "-" + kind + ".npz")
            np.savez_compressed(path, **data)
            manifest["files"][path.name] = hash_of(path)
    (f / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    make(p.parse_args().root)
