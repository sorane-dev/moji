"""Recover multi-character strips from the original annotated pages.

Never break an internal stroke by padding individual tiles. An invertible
piecewise vertical map assigns cells to characters. The original relative
lengths supply another, separately sampled sequence of typesetting variables.
"""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import time
import cv2
import numpy as np

from archive import PAGE, A, B, ROOT, pair_split, records

cv2.setNumThreads(1)
SPLITS = ["train", "val", "test"]


def group(root):
    # Only pair edges admitted in the previous experiment. This preserves
    # entire ordered-pair holdouts when composing longer strips.
    db, _, rows, bp, idx = records(root, True)
    labels = json.loads((root / "joining/config.json").read_text())["classes"]
    lut = np.zeros(0x110000, "int32")
    lut[labels] = np.arange(1, len(labels) + 1)
    out = defaultdict(list)
    stats = {}
    for i, s in enumerate(SPLITS):
        pool = idx[s] if i == 0 else np.concatenate([idx[s], idx[s + "-novel"]])
        accepted = rows[pool]
        accepted = accepted[(lut[accepted[:, 3:5]] != 0).all(1)]
        edges = {(int(r[PAGE]), int(r[A])): int(r[B]) for r in accepted}
        ends = {(int(r[PAGE]), int(r[B])) for r in accepted}
        assert len(edges) == len(ends) == len(accepted)
        count = 0
        for pg, first in sorted(edges.keys() - ends):
            seq = [first]
            while (pg, seq[-1]) in edges:
                seq.append(edges[pg, seq[-1]])
                if len(seq) > 800:
                    raise ValueError("invalid column")
            count += len(seq) - 1
            out[pg].append((i, seq))
        assert count == len(edges)
        stats[s] = count
    return db, labels, lut, out, stats


def prepare(img, boxes):
    x, y, w, h = boxes.T
    n = len(boxes)
    # A common horizontal scale and origin for the entire strip preserve
    # displacements of characters away from the column center.
    x0 = int(x.min())
    width = int((x + w).max() - x0)
    top = int(y[0])
    end = int(y[-1] + h[-1])
    if min(x0, top) < 0 or x0 + width > img.shape[1] or end > img.shape[0] or width < 14:
        return
    sy = np.r_[top, (y[1:] + y[:-1] + h[:-1]) * 0.5, end]
    pitch = np.diff(sy)
    if pitch.min() < 11.0 or width > 2.1 * np.median(pitch) or np.min(pitch / width) < 0.23:
        return
    if np.max(pitch / width) > 3.1:
        return
    patch = img[top:end, x0 : x0 + width].copy()
    # Keep a slim allowance outside each annotation for a joining stroke.
    left = x - x0
    for j in range(n):
        a, b = np.rint(sy[j : j + 2] - top).astype(int)
        if j > 0:
            st = max(0, round(min(0.18 * pitch[j], 0.18 * pitch[j - 1])))
            x_left = max(0, min(left[j], left[j - 1]) - 2)
            r = max(left[j] + w[j], left[j - 1] + w[j - 1]) + 2
            patch[a : a + st, :x_left] = 255
            patch[a : a + st, r:] = 255
            a += st
        if j + 1 < n:
            st = max(0, round(min(0.18 * pitch[j], 0.18 * pitch[j + 1])))
            x_left = max(0, min(left[j], left[j + 1]) - 2)
            r = max(left[j] + w[j], left[j + 1] + w[j + 1]) + 2
            patch[b - st : b, :x_left] = 255
            patch[b - st : b, r:] = 255
            b -= st
        patch[a:b, : max(0, left[j] - 2)] = 255
        patch[a:b, left[j] + w[j] + 2 :] = 255
    # Use the same rounded boundary on the two sides of every join.
    res = []
    for start, stop in zip(sy[:-1], sy[1:], strict=True):
        p = patch[round(start) - top : round(stop) - top]
        q = cv2.resize(
            p, (56, 64), interpolation=cv2.INTER_AREA if min(p.shape) >= 58 else cv2.INTER_CUBIC
        )
        res.append(q)
    z = np.stack(res)
    hist = np.bincount(z.ravel(), minlength=256).cumsum()
    lo, mid, hi = np.searchsorted(hist, z.size * np.array([0.019, 0.47, 0.74]))
    delta = hi - lo
    if delta < 44 or mid < lo + 0.39 * delta:
        return
    lut = np.clip(((lo + 0.72 * delta) - np.arange(256)) * (255 / (0.54 * delta)), 0, 255).astype(
        "uint8"
    )
    ink = np.pad(lut[z], ((0, 0), (0, 0), (4, 4)))
    amount = ink.mean((1, 2)) / 255
    if amount.min() < 0.012 or amount.max() > 0.49:
        return
    footprint = np.column_stack(
        [
            (x + 0.5 * w - x0) * 56 / width + 4,
            w * 56 / width,
            pitch * 56 / width,
            h * 56 / width,
            (y - sy[:-1]) * 56 / width,
            (y + h - sy[1:]) * 56 / width,
        ]
    )
    return ink, footprint.astype("float32")


def shard(job):
    import pyarrow.parquet as pq

    file, folder, base, requests, lut, names, key = job
    dest = folder / (file.stem + ".npz")
    if dest.exists():
        with np.load(dest) as z:
            if str(z["key"]) == key:
                return dest
        raise ValueError("strip format or page key changed")
    items = defaultdict(list)
    page = base
    for batch in pq.ParquetFile(file).iter_batches(batch_size=5, use_threads=False):
        for row in batch.to_pylist():
            pg = page
            page += 1
            if pg not in requests:
                continue
            raw = row["image"]["bytes"]
            assert (
                names[pg]["id"] == row["image_id"] and names[pg]["sha"] == sha256(raw).hexdigest()
            )
            im = cv2.imdecode(
                np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE | cv2.IMREAD_IGNORE_ORIENTATION
            )
            boxes = np.rint(row["objects"]["bbox"]).astype("int32")
            cps = np.asarray([int(t[2:], 16) for t in row["objects"]["category"]])
            for split, seq in requests[pg]:
                box = boxes[seq]
                result = prepare(im, box)
                if result is None:
                    continue
                mask, geometry = result
                ns = len(seq)
                y = lut[cps[seq]]
                assert (y > 0).all()
                items["x"].append(mask)
                items["metrics"].append(geometry)
                items["y"].append(y)
                items["boxes"].append(box)
                items["id"].append(
                    np.column_stack(
                        [np.full(ns, pg), seq, np.full(ns, split), np.arange(ns), np.full(ns, ns)]
                    ).astype("int32")
                )
    temp = dest.with_suffix(".part.npz")
    np.savez(temp, key=key, **{k: np.concatenate(v) for k, v in items.items()})
    temp.replace(dest)
    print(dest, len(items["x"]), sum(len(t) for t in items["x"]), flush=True)
    return dest


def rows(data, n, novel=False):
    ident = data["id"]
    ix = np.flatnonzero(ident[:, 3] + n <= ident[:, 4])
    return ix[data["novel"][ix[:, None] + np.arange(n - 1)].any(1)] if novel else ix


def generate(root, workers):
    import pyarrow.parquet as pq

    db, codes, lut, sets, stats = group(root)
    folder = root / "columns"
    shards = folder / "parts"
    shards.mkdir(parents=True, exist_ok=True)
    files = sorted((root / "sources/codh/data").glob("train-*.parquet"))
    cfg = dict(revision=db["revision"], books=db["books"], classes=codes, format=1, pairs=stats)
    key = sha256(json.dumps(cfg).encode()).hexdigest()
    jobs = []
    t = time.monotonic()
    p = 0
    for f in files:
        end = p + pq.ParquetFile(f).metadata.num_rows
        positions = {k: sets[k] for k in range(p, end) if k in sets}
        jobs.append((f, shards, p, positions, lut, {k: db["pages"][k] for k in positions}, key))
        p = end
    assert p == len(db["pages"])
    with ProcessPoolExecutor(max_workers=workers) as ex:
        paths = list(ex.map(shard, jobs))
    saving = defaultdict(lambda: defaultdict(list))
    hashes = sha256(key.encode())
    for path in paths:
        with np.load(path) as z:
            if "id" not in z:
                assert z.files == ["key"]
                continue
            ident = z["id"]
            for k in ("id", "boxes", "metrics", "x", "y"):
                d = z[k]
                for j, s in enumerate(SPLITS):
                    saving[s][k].append(d[ident[:, 2] == j])
    details = {}
    bk = np.asarray([db["books"].index(p["book"]) + 1 for p in db["pages"]])
    for split in SPLITS:
        data = {k: np.concatenate(v) for k, v in saving.pop(split).items()}
        ident = data["id"]
        data["b"] = bk[ident[:, 0]]
        assert np.array_equal(ident[:, 0], ident[np.arange(len(ident)) - ident[:, 3], 0])
        letters = np.asarray([0] + codes)[data["y"]]
        edge = pair_split(letters, np.roll(letters, -1)) & (ident[:, 3] < ident[:, 4] - 1)
        if split == "train":
            assert not edge.any()
        data["novel"] = edge
        for k in sorted(data):
            hashes.update(memoryview(data[k]).cast("B"))
        info = dict(
            tiles=len(ident), chains=int((ident[:, 3] == 0).sum()), works=len(np.unique(data["b"]))
        )
        for n in range(2, 9):
            all_ix = rows(data, n)
            held = rows(data, n, True)
            info[n] = [len(all_ix), len(held), len(np.unique(data["b"][held]))]
        details[split] = info
        print(split, info, round(time.monotonic() - t, 2), flush=True)
        np.savez(folder / (split + ".npz"), **data)
    cfg.update(key=hashes.hexdigest(), count=details)
    (folder / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")


def open_split(root, split):
    if split not in SPLITS:
        raise ValueError(split)
    with np.load(root / f"columns/{split}.npz") as z:
        return dict(z)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=4)
    generate(**vars(p.parse_args()))
