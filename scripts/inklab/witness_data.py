"""Paired examples of identical content in two type designs, training rows only.

Extract components of the printed black and interior white regions. Assign
them a reproducible random order for omission or repetition during training.
A connected printed region may represent part of a stroke or many strokes.
No path name, character number or test image goes into the learned features.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json

import cv2
import numpy as np

from tree_data import Corpus
from sources import ROOT, hash_of


def marks(ink, white, gen):
    x = ink < 128 if white else ink >= 128
    n, mass, stats, _ = cv2.connectedComponentsWithStats(
        x.astype(np.uint8), connectivity=4 if white else 8
    )
    size = stats[:, cv2.CC_STAT_AREA]
    valid = size >= 4
    valid[0] = False
    if white:
        valid[mass[0, 0]] = False
    # Never count a very large sole contour as a droppable component.
    if not white:
        valid[size > max(1, x.sum()) * 0.68] = False
    ids = np.flatnonzero(valid)
    if len(ids) > 60:
        ids = ids[np.argsort(-size[ids])[:60]]
    rank = np.zeros(n, np.uint8)
    rank[ids] = gen.permutation(len(ids)) + 1
    return rank[mass], len(ids)


def build(root, dest, seed):
    start = monotonic()
    db = Corpus(root)
    rows = db.rows["train"]
    path = db.folder / "train.npy"
    assert hash_of(path) == db.config["sources"]["train"]
    chars = "".join(c for c, _, _ in rows)
    assert not set(chars) & set(c for part in ("val", "test") for c, _, _ in db.rows[part])
    fields = db.ink("train")
    dest.mkdir(exist_ok=True, parents=True)
    file = dest / "glyphs.npy"
    a = np.lib.format.open_memmap(
        file.with_suffix(".tmp"), mode="w+", shape=(len(chars), 2, 64, 64, 3), dtype=np.uint8
    )
    counts = np.zeros((len(chars), 2, 2), np.uint8)
    clock = np.random.default_rng(seed)
    for i, entry in enumerate(fields):
        for j, cut in enumerate(entry):
            tile = cv2.resize(cut[..., 0], (64, 64), interpolation=cv2.INTER_AREA)
            a[i, j, ..., 0] = tile
            for k in range(2):
                a[i, j, ..., k + 1], counts[i, j, k] = marks(tile, bool(k), clock)
        if i % 4096 == 0:
            print("building", i, round(monotonic() - start, 2), flush=True)
    a.flush()
    del a
    file.with_suffix(".tmp").replace(file)
    np.save(dest / "counts.npy", counts)
    info = dict(
        version=1,
        seed=seed,
        corpus=db.version,
        source=db.config["sources"]["train"],
        glyphs=hash_of(file),
        counts=hash_of(dest / "counts.npy"),
        chars=chars,
        availability=(counts > 0).mean(0).tolist(),
        frequency=counts.mean(0).tolist(),
    )
    (dest / "config.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")
    print(
        len(chars),
        info["availability"],
        info["frequency"],
        round(monotonic() - start, 2),
        flush=True,
    )


def load(src):
    data = json.loads((src / "config.json").read_text())
    arrays = []
    for key in ["glyphs", "counts"]:
        file = src / (key + ".npy")
        assert hash_of(file) == data[key]
        arrays.append(np.load(file))
    return data, *arrays


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT / "reserve")
    parser.add_argument("--out", type=Path, default=ROOT / "witness-data")
    parser.add_argument("--seed", type=int, default=791134)
    a = parser.parse_args()
    build(a.root, a.out, a.seed)
