"""Trace boundaries through whitespace, then infer cross-position fragments.

A seam separates the two layers rather than tracing a stroke of either
glyph. Its coordinate may vary by one pixel per scanline. A flat proposal
and ones with a broad valley or peak cover different interlocks. Score
complete pairs of fragments with evidence from comparable training rows.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from fragments import partitions, divisions, audit
from joint_parts import learn
from pieces_data import Pieces, STYLES
from sources import ROOT

cv2.setNumThreads(1)


def seams(images):
    n, h, w = images.shape
    assert (h, w) == (128, 128)
    # X is the index of the first column on the right side of the seam.
    # A transition costs more at the center of a heavy stroke.
    a = images.astype("float32") / 255.0
    thick = np.stack(
        [cv2.distanceTransform((im >= 128).astype(np.uint8), cv2.DIST_L2, 3) for im in images]
    )
    a = a * a + 0.17 * thick**2
    cross = np.minimum(a[:, :, :-1], a[:, :, 1:])
    # The three pools of start shapes are deliberately independent of
    # the IDS and the font. Only seam scoring knows which symbols recur.
    centers = np.array([17, 27, 37, 47, 57, 67, 77, 87, 97, 107, 34, 52, 70, 88, 44, 62, 80, 98])
    slopes = np.array([0] * 10 + [1] * 4 + [-1] * 4, np.float32)
    col = centers[:, None] + np.arange(-27, 28)[None, :]
    invalid = (col <= 5) | (col >= 123)
    loc = np.clip(col, 1, 127)
    shape = (np.minimum(1.0, abs(np.arange(h) - 63.5) / 40.0) - 0.55) * 21.0
    pos = centers[None, :, None] + slopes[None, :, None] * shape[:, None, None]
    penalty = (0.00019 * (col[None] - pos) ** 2 + invalid[None] * 1000.0).astype("float32")
    span = np.zeros((n, len(centers), col.shape[1] + 2), np.float32)
    span[:, :, 0] = span[:, :, -1] = 1.0e7
    moves = np.empty((h, n, *col.shape), np.int8)
    for y in range(h):
        v = span[:, :, 1:-1]
        cost_left = span[:, :, :-2] + 0.015
        r = span[:, :, 2:] + 0.015
        best = np.minimum(cost_left, r)
        step = moves[y]
        step[:] = (r < v) & (r <= cost_left)
        step -= (cost_left < v) & (cost_left < r)
        v[:] = np.minimum(best, v) + cross[:, y, :][:, loc - 1] + penalty[y]
    i = np.arange(n)[:, None]
    j = np.arange(len(centers))[None, :]
    pick = span[:, :, 1:-1].argmin(2)
    out = np.empty((n, len(centers), h), np.int16)
    for y in range(h - 1, -1, -1):
        out[:, :, y] = loc[j, pick]
        pick += moves[y, i, j, pick]
    return out


def propose(img, curves):
    # Retain conventionally separated components whenever possible.
    # For equivalent cuts (same pixels above 25% coverage), keep only
    # the cheapest curved seam. Both full component thresholds and the
    # old straight alternatives remain available to reproduce comparison.
    yield from divisions(img)
    x = np.arange(128, dtype=np.int16)
    y0, x0 = np.where(img >= 64)
    seen = set()
    for pos in curves:
        hit = x0 < pos[y0]
        code = np.packbits(hit).tobytes()
        if code in seen:
            continue
        seen.add(code)
        yield x[None, :] < pos[:, None], 3


def build(root, style, limit=0, bank=None):
    start = monotonic()
    bank = Pieces(root) if bank is None else bank
    rows = bank.rows["train"][: limit or None]
    dest = root / "routed-parts" / style
    dest.mkdir(parents=True, exist_ok=True)
    k = STYLES.index(style) if style in STYLES else style
    boxes = []
    unary = []
    desc = []
    method = []
    offset = [0]
    with (dest / "options.bin").open("wb") as file:
        for i in range(0, len(rows), 32):
            batch = []
            for c, q, _ in rows[i : i + 32]:
                image = bank.get(k, c)[..., 0]
                batch.append(image.T if q[0] == "⿱" else image)
            X = np.stack(batch)
            for img, curves in zip(X, seams(X), strict=True):
                for value, box, v, m, left in partitions(img, True, propose(img, curves)):
                    boxes.append(box)
                    unary.append(value)
                    desc.append(v.astype("float16"))
                    method.append(m)
                    file.write(np.packbits(left > 0, axis=1).tobytes())
                assert len(unary) > offset[-1]
                offset.append(len(unary))
            if i % 1024 == 0:
                print(style, i, len(unary), round(monotonic() - start, 2), flush=True)
    np.savez(
        dest / "choices.npz",
        u=np.array(unary, dtype="float32"),
        box=np.array(boxes, dtype="float32"),
        vec=np.stack(desc),
        method=np.array(method, dtype="int8"),
        offset=np.array(offset, dtype="int32"),
    )
    print(
        style, len(rows), len(unary), np.bincount(method), round(monotonic() - start, 1), flush=True
    )


def select(root, folder="routed-parts", candidates="routed-parts"):
    for name in STYLES:
        source = root / candidates / name
        base = root / folder / name
        with np.load(base / "model.npz") as z:
            pick = z["index"]
        with np.load(source / "choices.npz") as z:
            offset = z["offset"]
        all_masks = np.memmap(
            source / "options.bin", dtype="uint8", mode="r", shape=(int(offset[-1]), 128, 16)
        )
        keep = all_masks[offset[:-1] + pick]
        np.save(base / "mask.npy", keep)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--step", choices=["prepare", "learn", "write", "audit", "all"], default="all")
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    if a.step in ("all", "prepare"):
        with ProcessPoolExecutor(max_workers=a.workers) as ex:
            list(ex.map(partial(build, a.root), STYLES))
    if a.step in ("learn", "all"):
        learn(a.root, 1.0, 0.68, "routed-parts", "routed-parts")
    if a.step in ("write", "all"):
        select(a.root)
    if a.step in ("all", "audit"):
        audit(a.root, "routed-parts")


if __name__ == "__main__":
    main()
