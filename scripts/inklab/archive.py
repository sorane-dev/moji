"""Read only locally processed images. Never fit a label map to held-out books."""

import hashlib
import json
from pathlib import Path
import numpy as np

ROOT = Path("work/inklab")
PAGE, A, B, U, V, X, Y, W, H, SEAM, INK, QUALITY = range(12)


def pair_split(u, v):
    """Hold out whole ordered labels, not individual examples."""
    return ((u.astype("int64") * 3571 + v * 7919 + u.astype("int64") * v * 101) % 103) < 10


def records(root=ROOT, two=False):
    group = "two" if two else "one"
    folder = root / "crops"
    database = json.loads((folder / "books.json").read_text())
    pages = database["pages"]
    books = database["books"]
    shards = [np.load(folder / f"{group}-{i}.npy") for i in range(11)]
    a = np.concatenate(shards)
    page_books = np.array([books.index(p["book"]) + 1 for p in pages])
    bp = page_books[a[:, PAGE]]
    indices = np.arange(len(a))
    # A near-blank crop or graphic should not define a class.
    ok = (a[:, INK] >= 65) & (a[:, INK] <= 455) & (a[:, QUALITY] >= 51)
    ok &= np.array([p["unique"] for p in pages])[a[:, PAGE]]
    if two:
        ok &= (a[:, SEAM] > 44) & (a[:, SEAM] < 84)
    data = {}
    for split in ["train", "val", "test"]:
        mask = np.isin(bp, [books.index(b) + 1 for b in database[split]]) & ok
        if two:
            unseen = pair_split(a[:, U], a[:, V])
            if split != "train":
                data[split + "-novel"] = indices[mask & unseen]
            mask &= ~unseen
        data[split] = indices[mask]
    return database, shards, a, bp, data


def vocab(a, idx, min_samples):
    u, n = np.unique(a[idx, U], return_counts=True)
    return [int(k) for k, f in zip(u, n) if f >= min_samples]


def gather(root, two, shards, idx):
    group = "two" if two else "one"
    folder = root / "crops"
    height = 128 if two else 64
    out = np.empty((len(idx), height, 64), np.uint8)
    offset = 0
    for i, rows in enumerate(shards):
        sub = (idx >= offset) & (idx < offset + len(rows))
        if sub.any():
            arr = np.memmap(
                folder / f"{group}-{i}.bin", np.uint8, mode="r", shape=(len(rows), height, 64)
            )
            ii = np.flatnonzero(sub)
            for j in range(0, len(ii), 8192):
                sl = ii[j : j + 8192]
                out[sl] = arr[idx[sl] - offset]
        offset += len(rows)
    return out


def dataset(root, two=False, split="train", classes=None, min_samples=180):
    db, shards, rows, books, ids = records(root, two)
    if classes is None:
        if two:
            raise ValueError("pair model must share the single-character alphabet")
        classes = vocab(rows, ids["train"], min_samples)
    lut = np.zeros(0x110000, np.int32)
    lut[classes] = np.arange(1, len(classes) + 1)
    cols = slice(U, V + 1 if two else V)
    labels = lut[rows[:, cols]]
    ids = ids[split]
    ids = ids[(labels[ids] != 0).all(-1)]
    return dict(
        x=gather(root, two, shards, ids),
        y=labels[ids].astype(np.int64),
        b=books[ids],
        ids=ids,
        rows=rows[ids],
        books=db["books"],
        classes=classes,
        key=hashlib.sha256(ids.astype("<i8").tobytes()).hexdigest(),
    )
