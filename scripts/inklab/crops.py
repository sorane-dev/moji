"""Page -> book-indexed, contrast-normalized ink. Keep real two-box sequences.

The COCO edition numbers the column's character ids C0001, ... but drops
per-object ids. Only use adjacent, geometry-consistent pairs on pages with
a complete one-to-one id mapping. No inferred label for an allograph.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pyarrow.parquet as pq

from historical_data import ROOT, REV

cv2.setNumThreads(1)
SIDE = 64
# Columns of the integer record, offsets index the source page & annotation.
PAGE, A, B, U, V, X, Y, W, H, SEAM, INK, QUALITY = range(12)
N_FIELDS = 12


def crop(im, box, tall, seam):
    x, y, w, h = box
    a = im[y : y + h, x : x + w]
    if min(a.shape) < 14:
        return None
    q = min(56 / w, (118 if tall else 56) / h)
    W, H = max(1, round(w * q)), max(1, round(h * q))
    a = cv2.resize(a, (W, H), interpolation=cv2.INTER_AREA if q <= 1 else cv2.INTER_CUBIC)
    # The dark tail, median and paper quantile are local to the bbox.
    hist = np.bincount(a.ravel(), minlength=256).cumsum()
    lo, mid, hi = np.searchsorted(hist, a.size * np.array([0.023, 0.47, 0.78]))
    delta = hi - lo
    if delta < 32 or mid < lo + 0.39 * delta:
        return None
    # Threshold in optical-density order. Keep a gray transition for fine strokes.
    low = lo + 0.18 * delta
    white = lo + 0.72 * delta
    lut = np.clip((white - np.arange(256)) * (255 / (white - low)), 0, 255).astype("uint8")
    a = cv2.LUT(a, lut)
    ratio = float(a.mean() / 255)
    if ratio < 0.035 or ratio > 0.5:
        return None
    output = np.zeros((SIDE * (tall + 1), SIDE), np.uint8)
    yy = (output.shape[0] - H) // 2
    xx = (SIDE - W) // 2
    output[yy : yy + H, xx : xx + W] = a
    return output, round(yy + (seam - y) * H / h) if tall else -1, round(1000 * ratio), int(delta)


def pairs(cols, n, boxes):
    if not cols:
        return
    try:
        col_order = [[int(i[1:]) - 1 for i in c] for c in cols]
    except ValueError:
        return
    if sorted(i for c in col_order for i in c) != list(range(n)):
        return
    for c in col_order:
        for a, b in zip(c, c[1:]):
            x1, y1, w1, h1 = boxes[a]
            x2, y2, w2, h2 = boxes[b]
            if not (0.36 < w1 / max(1, w2) < 2.8 and 0.48 < h1 / max(1, h2) < 2.08):
                continue
            if abs((2 * x1 + w1) - (2 * x2 + w2)) > 0.85 * (w1 + w2):
                continue
            if not (-0.24 * h1 < y2 - y1 - h1 < 0.31 * h1):
                continue
            x = min(x1, x2)
            w = max(x1 + w1, x2 + w2) - x
            h = y2 + h2 - y1
            if 1.15 * w < h < 3.7 * w:
                yield a, b, (x, y1, w, h), (y1 + h1 + y2) * 0.5


def run_shard(args):
    shard, file, folder, base, force = args
    done = folder / f"pages-{shard}.json"
    if not force and done.exists():
        return json.loads(done.read_text())
    meta = []
    seen_count = 0
    rows = [[], []]
    streams = [(folder / f"{s}-{shard}.bin").open("wb") for s in ("one", "two")]
    for batch in pq.ParquetFile(file).iter_batches(batch_size=4, use_threads=False):
        for row in batch.to_pylist():
            page = base + len(meta)
            obj = row["objects"]
            n = len(obj["bbox"])
            seen_count += n
            raw = row["image"]["bytes"]
            meta.append(
                dict(
                    id=row["image_id"],
                    book=row["book_id"],
                    sha=hashlib.sha256(raw).hexdigest(),
                    n=n,
                )
            )
            if not n:
                continue
            im = cv2.imdecode(
                np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE | cv2.IMREAD_IGNORE_ORIENTATION
            )
            assert im.shape == (row["height"], row["width"])
            boxes = [tuple(round(i) for i in box) for box in obj["bbox"]]
            cp = [int(t[2:], 16) for t in obj["category"]]
            valid = [
                not p
                and (
                    0x3041 <= u <= 0x3096
                    or 0x30A1 <= u <= 0x30FA
                    or 0x3400 <= u <= 0x9FFF
                    or 0x20000 <= u <= 0x323AF
                )
                for u, p in zip(cp, obj["is_pua"])
            ]
            for a, (x, y, w, h) in enumerate(boxes):
                if not valid[a] or min(x, y) < 0 or not 0.27 * h < w < 3.6 * h:
                    continue
                sample = crop(im, (x, y, w, h), 0, 0)
                if sample is None:
                    continue
                arr, seam, ink, delta = sample
                streams[0].write(arr)
                rows[0].append([page, a, -1, cp[a], 0, x, y, w, h, seam, ink, delta])
            for a, b, box, sy in pairs(row["columns"]["char_ids"], n, boxes):
                if not (valid[a] and valid[b]) or min(box) < 0:
                    continue
                sample = crop(im, box, 1, sy)
                if sample is None:
                    continue
                arr, seam, ink, delta = sample
                streams[1].write(arr)
                rows[1].append([page, a, b, cp[a], cp[b], *box, seam, ink, delta])
    for s, stream, records in zip(("one", "two"), streams, rows):
        stream.close()
        np.save(folder / f"{s}-{shard}.npy", np.array(records, "int32").reshape(-1, N_FIELDS))
    print(shard, len(meta), seen_count, len(rows[0]), len(rows[1]), flush=True)
    done.write_text(json.dumps(meta))
    return meta


def prepare(root=ROOT, workers=7, force=False):
    folder = root / "crops"
    folder.mkdir(exist_ok=True, parents=True)
    files = sorted((root / "sources" / "codh" / "data").glob("train-*.parquet"))
    if len(files) != 11:
        raise ValueError("fetch all 11 shards of the page edition first")
    jobs = []
    count = 0
    for i, f in enumerate(files):
        jobs.append((i, f, folder, count, force))
        count += pq.ParquetFile(f).metadata.num_rows
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pages = sum(pool.map(run_shard, jobs), [])
    books = sorted(set(p["book"] for p in pages))
    used = set()
    for p in pages:
        p["unique"] = p["sha"] not in used
        used.add(p["sha"])
    assert len(pages) == count == 6151 and len(books) == 44
    assert sum(p["n"] for p in pages) == 1086160
    # No page or crop of a held-out work is used for the generator.
    test = books[1::6]
    validation = books[3::6]
    train = sorted(set(books) - set(test + validation))
    inventory = {
        "revision": REV,
        "books": books,
        "train": train,
        "val": validation,
        "test": test,
        "pages": pages,
    }
    (folder / "books.json").write_text(json.dumps(inventory, indent=1))
    print("unique", len(used), "pages", len(pages))
    for name in ["one", "two"]:
        ids = np.concatenate([np.load(folder / f"{name}-{i}.npy") for i in range(len(files))])
        bp = np.array([books.index(p["book"]) for p in pages])[ids[:, PAGE]]
        print(name, len(ids), len(np.unique(ids[:, U])))
        print(" ".join(f"{book}={int((bp == j).sum())}" for j, book in enumerate(books)))
        print(
            {
                s: int(np.isin(bp, [books.index(b) for b in inventory[s]]).sum())
                for s in ["train", "val", "test"]
            }
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=7)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--force", action="store_true")
    prepare(**vars(p.parse_args()))
