"""Recurring printed shapes as weak supervision for estimating stable ink.

A matched repeat is another capture with the same text, jibo and occupied
height. Similarity cannot establish that two impressions used the same
physical piece of type. Registered consensus is a proxy, not a pristine
master. Only the training partition may supervise a restoration model.
"""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np

from sorts_data import ROOT, lookup, data
from sorts import bodycode

cv2.setNumThreads(1)
DONORS = 5
FIND = 9
CHUNK = 768


def candidates(x, y, b):
    labels = np.column_stack([y, b])
    groups = defaultdict(list)
    for i, row in enumerate(labels):
        groups[tuple(row)].append(i)
    out = [[] for _ in x]
    for g in groups.values():
        if len(g) < 4:
            continue
        # Generation never sees this neighbor search. A low frequency
        # preselection reduces the number of affine fits for common singles.
        z = x[g].reshape(len(g), x.shape[1] // 4, 4, 16, 4).mean((2, 4), dtype="float32")
        z = np.sqrt(z + 6).reshape(len(g), -1)
        z -= z.mean(1, keepdims=True)
        z /= np.maximum(np.linalg.norm(z, axis=1, keepdims=True), 1.0e-4)
        a = z @ z.T
        np.fill_diagonal(a, -2.0)
        idx = np.argsort(-a, axis=1, kind="stable")[:, : min(FIND, len(g) - 1)]
        for r, t in enumerate(g):
            out[t] = np.asarray(g)[idx[r]]
    return out


def transform(a, t):
    h, w = a.shape
    return cv2.warpAffine(
        a,
        t,
        (w, h),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0,
    )


def fit(small, dest, source):
    start = np.eye(2, 3, dtype="float32")
    try:
        _, t = cv2.findTransformECC(
            small[dest],
            small[source],
            start,
            cv2.MOTION_AFFINE,
            (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 18, 3.0e-5),
            None,
            3,
        )
    except cv2.error:
        return None
    if not np.isfinite(t).all():
        return None
    v = t[:, :2] - np.eye(2)
    shift = t[:, 2] + v @ np.asarray([15.5, (small.shape[1] - 1) * 0.5])
    if np.linalg.norm(v) > 0.22 or np.linalg.norm(shift) > 4.3:
        return None
    t[:, 2] = 2 * t[:, 2] - 0.5 * v.sum(1)
    return t


def matched(x, small, pool, i):
    if len(pool[i]) < 3:
        return None
    q = x[i].astype("float32") / 255
    qa = cv2.GaussianBlur(q, (5, 5), 0.88)
    q2 = float(np.sum(qa * qa))
    choices = []
    for j in pool[i]:
        t = fit(small, i, j)
        if t is None:
            continue
        v = transform(x[j], t).astype("float32") / 255
        blurred = cv2.GaussianBlur(v, (5, 5), 0.88)
        # Cosine reduces the influence of inking strength. The winning
        # impressions must still overlap locally at nearly full resolution.
        r2 = float(np.sum(blurred * blurred))
        score = float(np.sum(qa * blurred)) / np.sqrt(max(q2 * r2, 1.0e-8))
        if score < 0.685:
            continue
        choices.append((score, j, t, v))
    if len(choices) < 2:
        return None
    choices.sort(key=lambda row: -row[0])
    choices = choices[:DONORS]
    scores = np.asarray([z[0] for z in choices])
    if scores[0] < 0.78:
        return None
    # Weight down uncertain matches, and never allow a sole surviving
    # impression. Keep a record of all transforms to inspect alignments.
    keep = scores >= scores[0] - 0.095
    if np.sum(keep) < 2:
        return None
    choices = choices[: int(keep.sum())]
    scores = scores[keep]
    prob = np.exp((scores - scores[0]) / 0.048)
    prob /= prob.sum()
    mean = np.average(np.stack([z[-1] for z in choices]), axis=0, weights=prob)
    avg = (mean * 255).round().astype("uint8")
    donors = np.full(DONORS, -1, np.int32)
    affine = np.zeros((DONORS, 2, 3), "float32")
    weight = np.zeros(DONORS, "float32")
    rank = np.zeros(DONORS, "float32")
    for k, (score, j, t, v) in enumerate(choices):
        donors[k] = j
        affine[k] = t
        rank[k] = score
        weight[k] = prob[k]
    return (i, avg, donors, affine, weight, rank)


def build(root, workers, split, n, reuse):
    folder = root / "repeats"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{split}-{n}.npz"
    cfg = lookup(root, True)
    key = cfg["index_sha256"]
    if reuse and path.is_file():
        with np.load(path) as z:
            if z["key"].item() == key:
                return
        raise ValueError("index changed")
    pieces = folder / "chunks"
    pieces.mkdir(exist_ok=True)
    x, y, i, h = data(root, n, split, True)
    pool = candidates(x, y, bodycode(h, n))
    small = x.reshape(len(x), n * 32, 2, 32, 2).mean((2, 4), dtype="float32") / 255
    cols = ["index", "avg", "donors", "warp", "weight", "score"]
    by = defaultdict(list)
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for pos in range(0, len(x), CHUNK):
            part = pieces / f"{split}-{n}-{key[:12]}-{pos}.npz"
            if not reuse or not part.is_file():
                entries = list(
                    ex.map(
                        lambda k: matched(x, small, pool, k), range(pos, min(pos + CHUNK, len(x)))
                    )
                )
                entries = [r for r in entries if r is not None]
                if not entries:
                    continue
                args = {k: np.asarray(v) for k, v in zip(cols, zip(*entries), strict=True)}
                temp = part.with_suffix(".tmp.npz")
                np.savez(temp, **args)
                temp.replace(part)
            with np.load(part) as z:
                for c in cols:
                    by[c].append(z[c])
            print(
                split,
                n,
                pos,
                sum(len(v) for v in by["index"]),
                round(time.monotonic() - start, 1),
                flush=True,
            )
    out = {k: np.concatenate(v) for k, v in by.items()}
    active = out["donors"] >= 0
    dest = np.broadcast_to(out["index"][:, None], active.shape)[active]
    source = out["donors"][active]
    assert np.all(dest != source) and np.array_equal(y[dest], y[source])
    assert np.array_equal(np.rint(h[dest] / 100), np.rint(h[source] / 100))
    out["capture_id"] = i[out["index"]]
    out["support_id"] = np.where(active, i[out["donors"]], -1)
    temp = path.with_suffix(".tmp.npz")
    np.savez_compressed(temp, **out, key=key)
    temp.replace(path)
    info = dict(
        n=len(x),
        kept=len(out["index"]),
        min_donors=int(active.sum(1).min()),
        mean_donors=float(active.sum(1).mean()),
        score=float(out["score"][:, 0].mean()),
        key=key,
    )
    path.with_suffix(".json").write_text(json.dumps(info, indent=1) + "\n")
    print(split, n, info, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--reuse", action="store_true")
    p.add_argument(
        "--splits", nargs="+", choices=["train", "val", "test"], default=["val", "train", "test"]
    )
    a = p.parse_args()
    for split in a.splits:
        for n in [1, 2, 3] if split == "train" else [2, 3]:
            build(a.root, a.workers, split, n, a.reuse)
