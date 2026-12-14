"""Infer role exemplars from TRAINING ideographs, without stored skeletons.

Compare partitions at connected component boundaries in the writing direction.
The algorithm may select the wrong partition, especially for nesting or stroke
contact. Ambiguous or implausible samples should not become hard constraints.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from pieces_data import Pieces, STYLES
from sources import ROOT

cv2.setNumThreads(1)
SIZE = 128


def bounds(ink):
    x, y, w, h = cv2.boundingRect((ink >= 64).astype("uint8"))
    return np.array([x, y, x + w, y + h], np.float32)


def crop(ink, b):
    x, y, u, v = map(int, b)
    return ink[y:v, x:u]


def signature(a):
    m = cv2.resize(a, (16, 16), interpolation=cv2.INTER_AREA).astype("float32")
    s = cv2.GaussianBlur(m, (5, 5), 0.65)
    v = np.concatenate([s.ravel(), s.mean(0) * 2, s.mean(1) * 2])
    return v / max(1.0, float(np.linalg.norm(v)))


def cuts(im):
    # Pixels at low coverage are reassigned to the nearest component using
    # a distance transform to avoid assigning all antialiasing to one side.
    n, cc, stat, centers = cv2.connectedComponentsWithStats((im >= 128).astype(np.uint8), 8)
    active = np.flatnonzero(stat[1:, 4] >= 3) + 1
    order = active[np.argsort(centers[active, 0])]
    if len(order) > 1:
        keep = np.zeros(n, "uint8")
        keep[active] = 1
        _, labels = cv2.distanceTransformWithLabels(
            1 - keep[cc], cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_CCOMP
        )
        at = np.flatnonzero(keep[cc])
        rank = np.zeros(n, "int32")
        rank[order] = np.arange(len(order))
        lut = np.zeros(labels.max() + 1, "int32")
        lut[labels.ravel()[at]] = rank[cc.ravel()[at]]
        grid = lut[labels]
        for j in range(1, len(order)):
            left = centers[order[j - 1], 0]
            right = centers[order[j], 0]
            if right >= 16 and left <= 112:
                yield grid < j, True
    # If the two roles touch, consider low-ink cuts as a weak alternative.
    profile = im.sum(0).astype(float) / 255
    for start, stop in ((21, 51), (45, 75), (71, 106)):
        j = int(np.argmin(profile[start:stop])) + start
        if len(order) < 2 or profile[j] < 20:
            yield np.broadcast_to(np.arange(SIZE) < j, im.shape), False


def candidate(im, ref, prior=None):
    best = -100.0
    data = None
    for mask, coherent in cuts(im):
        a = im * mask
        b = im - a
        aa, bb = bounds(a), bounds(b)
        if aa[2] - aa[0] < 2 or bb[2] - bb[0] < 2:
            continue
        gap = bb[0] - aa[2]

        def side(part, box, r, side):
            shape = signature(crop(part, box))
            score = 0.75 * float(shape @ r)
            if prior and prior[side] is not None:
                sig, mu, sd = prior[side]
                z = np.abs(box - mu) / sd
                score += 0.78 * float(sig @ shape) - 0.032 * float(np.minimum(z, 6).mean())
            return score, shape

        ca, sa = side(a, aa, ref[0], 0)
        cb, sb = side(b, bb, ref[1], 1)
        val = ca + cb + 0.025 * coherent - 0.0016 * abs(gap - 1) - 0.0024 * max(0, -gap - 15)
        if val > best:
            data = (np.stack([aa, bb]), np.stack([a, b]), np.stack([sa, sb]), coherent)
            best = val
    if data is None:
        mask = np.arange(SIZE) < 64
        a = im * mask
        b = im - a
        if not a.any() or not b.any():
            raise RuntimeError("bad glyph extent")
        data = (np.stack([bounds(a), bounds(b)]), np.stack([a, b]), np.stack(ref), False)
    return data


def roles(q):
    return (q[0] + "0" + q[1], q[0] + "1" + q[2])


def build_priors(desc, boxes, rows):
    # Soft context for segmentation only. No validation/test glyph is used.
    groups = {}
    for i, (_, q, _) in enumerate(rows):
        for side, key in enumerate(roles(q)):
            groups.setdefault(key, []).append((i, side))
    priors = {}
    for key, values in groups.items():
        if len(values) < 4:
            continue
        a, b = zip(*values)
        mat = desc[a, b]
        center = mat.mean(0)
        center /= max(1.0e-6, np.linalg.norm(center))
        keep = mat @ center >= np.quantile(mat @ center, 0.18)
        rect = boxes[a, b][keep]
        priors[key] = center, np.median(rect, axis=0), np.maximum(3, rect.std(0))
    return priors


def process(args):
    root, style = args
    idx = Pieces(root)
    rows = idx.rows["train"]
    n = len(rows)
    source = idx.source[style][..., 0]
    out = idx.folder / (STYLES[style] + "-parts.npy")
    parts = np.lib.format.open_memmap(
        out.with_suffix(".tmp"), mode="w+", dtype="uint8", shape=(n, 2, 128, 128)
    )
    # Normalize the two axes so that the upper role is the transposed left role.
    desc = np.zeros((n, 2, 288), "float32")
    box = np.zeros((n, 2, 4), "float32")
    flags = np.zeros(n, bool)
    seen = {}
    priors = {}
    for iteration in range(2):
        for i, (c, q, _) in enumerate(rows):
            turn = q[0] == "⿱"
            ref = []
            for r in q[1:]:
                if (turn, r) not in seen:
                    raw = source[idx.index[r]]
                    a = raw.T if turn else raw
                    seen[turn, r] = signature(crop(a, bounds(a)))
                ref.append(seen[turn, r])
            im = source[idx.index[c]]
            box[i], sample, desc[i], flags[i] = candidate(
                im.T if turn else im, ref, [priors.get(k) for k in roles(q)]
            )
            if iteration:
                parts[i] = sample
            if i % 5000 == 0:
                print(style, iteration, i, n, flush=True)
        if not iteration:
            priors = build_priors(desc, box, rows)
        print(style, iteration, "connected", flags.mean(), box.mean(0))
    parts.flush()
    del parts
    out.with_suffix(".tmp").replace(out)
    np.savez(idx.folder / (STYLES[style] + "-boxes.npz"), box=box, desc=desc, flags=flags)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    a = p.parse_args()
    with ProcessPoolExecutor(max_workers=2) as pool:
        list(pool.map(process, [(a.root, i) for i in range(2)]))
