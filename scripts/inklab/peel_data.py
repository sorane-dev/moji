"""Unsupervised appearance references for disambiguating touching parts.

Build only from images and hypothesized cuts of the current collection.
Each side gets the average situated impression of its peers, a normalized
impression from *other* positions, and, if attested, the same symbol as a
complete output glyph of this collection. Do not load the answers of the
two external evaluation collections.
"""

import argparse
from pathlib import Path
from time import monotonic
import json
import cv2
import numpy as np

from joint_parts import token
from layer_data import BOOKS, InkBook
from pieces_data import Pieces, STYLES
from pieces_seam import bounds, crop
from role_data import make_index
from sources import ROOT, hash_of

cv2.setNumThreads(1)


def prepare(root, name):
    if name in STYLES:
        src = Pieces(root)
        k = STYLES.index(name)
        folder = root / "routed-parts" / name
        decisions = np.load(folder / "mask.npy", mmap_mode="r")
        version = hash_of(folder / "mask.npy")
    else:
        src = InkBook(root, name)
        k = "ink"
        folder = src.folder / "routed"
        decisions = np.load(folder / "left.npy", mmap_mode="r")
        version = hash_of(folder / "left.npy")
    rows = src.rows["train"]
    terms, index, keys, counts = make_index(rows)
    labels = keys[:, 1:]
    place = np.array([a.startswith("⿱") for a in terms])
    turns = place[labels[:, 0]]
    symbols = sorted(set(map(token, terms)))
    lut = {v: i for i, v in enumerate(symbols)}
    words = np.array([lut[token(s)] for s in terms])
    n = len(rows)
    out = root / "peel-data" / name
    out.mkdir(parents=True, exist_ok=True)
    data = np.lib.format.open_memmap(
        out / "parts.npy", mode="w+", dtype=np.uint8, shape=(n, 2, 128, 128)
    )
    templates = np.zeros((n, 2, 16, 16), np.float32)
    boxes = np.zeros((n, 3, 4), np.float32)
    whole = np.zeros((n, 16, 16), np.uint8)
    other = np.zeros((len(symbols), 16, 16), np.float32)

    def small(x):
        return cv2.resize(x, (16, 16), interpolation=cv2.INTER_AREA)

    tick = monotonic()
    for i, (c, q, _) in enumerate(rows):
        full = src.get(k, c)[..., 0]
        turn = turns[i]
        cut = np.unpackbits(decisions[i], axis=1)
        # Positions in the internal training bank are all left to right.
        if turn:
            full = full.T
            if name in BOOKS:
                cut = cut.T
        data[i, 0] = full * cut
        data[i, 1] = full - data[i, 0]
        for side in (0, 1):
            v = data[i, side]
            b = bounds(v)
            if min(b[2:] - b[:2]) < 1:
                raise ValueError((name, c, q))
            boxes[i, side] = b
            templates[i, side] = small(crop(v, b))
        b = bounds(full)
        boxes[i, 2] = b
        whole[i] = small(crop(full, b))
        if c in lut:
            other[lut[c]] = whole[i].T if turn else whole[i]
    data.flush()
    print(name, n, "rasterized", round(monotonic() - tick, 2), flush=True)

    # Average positioned ink and size-normalized impressions separately.
    def excluded(x):
        v = np.zeros((len(terms), *x.shape[2:]), np.float32)
        w = counts[labels].astype(np.float32)
        np.add.at(v, labels.ravel(), x.reshape(-1, *x.shape[2:]))
        view = tuple(slice(None) if i < 2 else None for i in range(x.ndim))
        return (v[labels] - x) / np.maximum(1.0, w[view] - 1), v

    down = data.reshape(n, 2, 16, 8, 16, 8).mean((3, 5), dtype=np.float32)
    position, _ = excluded(down)
    peer, total = excluded(templates)
    nb, unused = excluded(boxes[:, :2])
    avg = total / np.maximum(1.0, counts[:, None, None])
    avg[place] = avg[place].transpose(0, 2, 1)
    scale = counts / (counts + 1.5)
    summed = np.zeros_like(other)
    norm = np.zeros(len(summed), np.float32)
    np.add.at(summed, words, avg * scale[:, None, None])
    np.add.at(norm, words, scale)
    pair = words[labels]
    twin = pair[:, 0] == pair[:, 1]
    oth = summed[pair] - avg[labels] * scale[labels, None, None]
    mass = norm[pair] - scale[labels]
    t = labels[twin, ::-1]
    oth[twin] -= avg[t] * scale[t, None, None]
    mass[twin] -= scale[t]
    oth[mass < 1.0e-4] = 0.0
    cross = oth / np.maximum(1.0e-4, mass[:, :, None, None])
    full = other[pair]
    full[turns] = full[turns].transpose(0, 1, 3, 2)
    cross[turns] = cross[turns].transpose(0, 1, 3, 2)
    evidence = np.stack([position, peer, cross, full], 2)
    evidence = np.rint(evidence).clip(0.0, 255.0).astype(np.uint8)
    assert not np.any(evidence[:, :, 0][counts[labels] == 1])
    assert not np.any(evidence[:, :, 1][counts[labels] == 1])
    pred = np.where(
        (counts[labels] > 1)[:, :, None], nb, np.array([[6, 7, 56, 119], [56, 6, 122, 122]])
    )
    np.savez(
        out / "info.npz",
        counts=counts[labels],
        boxes=boxes,
        turns=turns,
        whole=whole,
        refs=evidence,
        prior=pred.astype("float32"),
        letters=np.array([c for c, q, j in rows]),
    )
    cfg = dict(
        bank=name,
        n=n,
        partitions=version,
        sha=hash_of(out / "info.npz"),
        images=hash_of(out / "parts.npy"),
    )
    (out / "source.json").write_text(json.dumps(cfg, indent=1) + "\n")
    print(
        name,
        "references",
        [int(v) for v in (evidence.max((3, 4)) > 0).sum((0, 1))],
        round(monotonic() - tick, 2),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--sets", nargs="+", choices=STYLES + BOOKS, default=STYLES + BOOKS)
    a = p.parse_args()
    for name in a.sets:
        prepare(a.root, name)
