"""Supervision from many printed masters. The central terminal is absent
from every observation, including the two images of the surrounding ink.
"""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
from pathlib import Path
from time import monotonic
import json

import cv2
import numpy as np

from elastic_curves import Contours
from sources import ROOT, hash_of, fonts
from tip_arcs import FRAME, curves, extract
from tip_labels import LABELS

FAMILIES = [
    "NotoSerifCJK-Light",
    "NotoSerifCJK-Regular",
    "NotoSerifCJK-Bold",
    "ShipporiMincho-Regular",
    "ShipporiMincho-Bold",
    "ZenOldMincho-Regular",
    "ZenOldMincho-Bold",
    "KaiseiOpti-Regular",
    "KaiseiOpti-Bold",
    "KaiseiHarunoUmi-Regular",
    "HinaMincho-Regular",
    "SawarabiMincho-Regular",
    "BIZUDMincho-Regular",
    "BIZUDMincho-Bold",
    "NotoSansCJK-Regular",
    "NotoSansCJK-Bold",
    "ZenKakuGothicNew-Regular",
    "ZenKakuGothicNew-Bold",
    "MPLUS1p-Regular",
    "BIZUDGothic-Regular",
    "BIZUDGothic-Bold",
]
# Neither a weight nor a cut of these families is seen during fitting.
HELD = ("BIZUD", "SawarabiMincho", "HinaMincho")
STYLE = [n.startswith(HELD) for n in FAMILIES]
SIDE = 32


def strip(ring, tip):
    lo, hi = tip.before, tip.after
    t = ring.time[:-1]
    if lo < hi:
        keep = ring.points[(t < lo) | (t > hi)]
        first = ring.points[t > hi]
        last = ring.points[t < lo]
        if len(first) + len(last) != len(keep):
            raise ValueError("bad arc")
        keep = np.concatenate([first, last])
    else:
        keep = ring.points[(t > hi) & (t < lo)]
    return np.vstack([ring.at(hi), keep, ring.at(lo)])


def observe(rings, tip, owners=None):
    # Compactly rasterize the rest of the character twice at 3x.
    # Full page and a frame whose positive x follows the stem.
    kept = [r.points if j != tip.layer else strip(r, tip) for j, r in enumerate(rings)]
    pts = np.concatenate(kept)
    splits = np.cumsum([len(p) for p in kept[:-1]])
    size = SIDE * 3

    def raster(p):
        target = np.zeros((size, size), np.uint8)
        arr = np.rint(p * (size * 16) - 8.0).astype(np.int32)
        contours = np.split(arr, splits)
        if owners is None:
            cv2.fillPoly(target, contours, 255, shift=4)
        else:
            # The engine emits overlapping filled strokes, while an
            # outline font normally places counters inside an outer ring.
            # A parity fill of all strokes would erase crossings.
            strokes = {}
            for s, c in zip(owners, contours, strict=True):
                strokes.setdefault(s, []).append(c)
            for group in strokes.values():
                if len(group) == 1:
                    cv2.fillPoly(target, group, 255, shift=4)
                else:
                    tile = np.zeros_like(target)
                    cv2.fillPoly(tile, group, 255, shift=4)
                    cv2.bitwise_or(tile, target, target)
        return cv2.resize(target, (SIDE, SIDE), interpolation=cv2.INTER_AREA)

    # Convert the neighbours to cut coordinates, without using any
    # measurements of the absent terminal.
    rel = (pts - tip.anchor) @ FRAME[tip.kind]
    small = raster((rel - [85, 0]) / 550 + 0.5)
    page = raster(pts / 1000.0)
    # Incoming angles and the pair of cut points are visible in the stump.
    shape = np.r_[tip.anchor, tip.depth, tip.width, tip.run.ravel()].astype("float32")
    return np.stack([small, page]), shape


def atomic(root, index, limit, probe=None):
    cv2.setNumThreads(1)
    then = monotonic()
    path = root / "nibs"
    labels = path / "hints.json"
    family = FAMILIES[index] if probe is None else probe
    src = fonts(root)[family]
    c = Contours(src)
    marks = json.loads(labels.read_text())["hints"]
    rows = []
    counts = Counter()
    for n, (ch, (total, hints)) in enumerate(marks.items()):
        if limit and n >= limit:
            break
        if probe is not None and LABELS[ch] not in (1, 4):
            continue
        if ord(ch) not in c.map:
            continue
        rings = curves(c.get(ch))
        found = extract(rings, hints)
        for t in found:
            im, f = observe(rings, t)
            # Never supply id, matching score, split, or point indices
            # to the generator. Keep them for checking the source later.
            label = [ord(ch), LABELS[ch], t.kind, t.stroke, t.layer, total]
            cut = [t.before, t.after, t.score]
            rows.append((label, cut, im, f, t.path))
            counts[t.kind] += 1
    c.close()
    label, cut, ink, feat, y = map(np.stack, zip(*rows))
    assert np.isfinite(feat).all() and np.isfinite(y).all()
    out = path / ("dev" if probe is not None else "smoke" if limit else "data")
    out.mkdir(exist_ok=True)
    dst = out / (family + ".npz")
    np.savez(dst, row=label.astype(np.int32), cut=cut, ink=ink, feat=feat, target=y)
    meta = {"font": hash_of(src), "labels": hash_of(labels), "sha256": hash_of(dst), "n": len(y)}
    dst.with_suffix(".json").write_text(json.dumps(meta, sort_keys=True) + "\n")
    print(
        index,
        family,
        len(rows),
        *[counts[i] for i in range(4)],
        round(monotonic() - then, 1),
        flush=True,
    )


def open_data(root, i, trial=False):
    path = root / "nibs" / ("smoke" if trial else "data") / (FAMILIES[i] + ".npz")
    meta = json.loads(path.with_suffix(".json").read_text())
    if hash_of(path) != meta["sha256"]:
        raise ValueError("shape data changed")
    with np.load(path) as f:
        return dict(f), meta


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--indices", type=int, nargs="+", default=list(range(len(FAMILIES))))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        tasks = [pool.submit(atomic, args.root, i, args.limit) for i in args.indices]
        for t in tasks:
            t.result()
