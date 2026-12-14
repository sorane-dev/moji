"""Match full training contours, without using point counts or pen order.

A glyph can have multiple disconnected topologies. Align the loops within a
topology with a minimum-cost assignment. For each closed loop first solve
for a cyclic phase, then for a monotone, nonuniform correspondence. Learn
the coordinates of a low-rank periodic curve in each such class.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from atlas_data import CHARS, Data, signed_area
from kana_data import PANEL
from sources import ROOT, hash_of


def length(p):
    return np.linalg.norm(np.roll(p, -1, axis=0) - p, axis=1)


def resample(p, n):
    arc = np.r_[0, np.cumsum(length(p))]
    t = arc[-1] * np.arange(n) / n
    return np.stack([np.interp(t, arc, np.r_[q, q[0]]) for q in p.T], axis=-1)


def unit(z):
    return z / np.maximum(1.0e-7, np.linalg.norm(z, axis=-1, keepdims=True))


def features(p):
    # Two scales of turning and a tangent. Deal symmetrically with
    # straight corners, rounded ends, and cusps pointing in or out.
    n = len(p)
    norm = np.clip(np.sqrt(p.var(0).sum()), 0.25, 1.0)
    z = [(p - p.mean(0)) / norm]
    for r, w in [(1, 0.075), (max(2, round(n / 85)), 0.22), (max(3, round(n / 32)), 0.14)]:
        a = unit(p - np.roll(p, r, 0))
        b = unit(np.roll(p, -r, 0) - p)
        z.extend([0.85 * w * (a + b), 0.76 * w * (a - b)])
    return np.hstack(z)


def phase(x, y):
    # Rotate y relative to x, then put the seam in an already agreeing
    # neighborhood. A poor seam would pin a serif to the stem.
    a, b = features(x), features(y)
    score = np.fft.irfft((np.fft.rfft(a, axis=0) * np.fft.rfft(b, axis=0).conj()).sum(1), n=len(a))
    shift = int(score.argmax())
    cost = ((a - np.roll(b, shift, 0)) ** 2).sum(1)
    edge = int(gaussian_filter1d(cost, max(1.0, len(x) * 0.03), mode="wrap").argmin())
    return shift, edge


def trace(cost, penalty=0.019):
    m, n = cost.shape
    a = np.empty((m + 1, n + 1), float)
    a[:, 0] = a[0] = np.inf
    a[0, 0] = 0.0
    # A row of min-plus dynamic programming is a prefix minimum. This is
    # equivalent to allowing only diagonal, right and downward moves.
    for i in range(1, m + 1):
        row = cost[i - 1]
        prefix = np.cumsum(row + penalty)
        z = np.minimum(a[i - 1, :-1], a[i - 1, 1:] + penalty)
        a[i, 1:] = np.minimum.accumulate(z + row - prefix) + prefix
    i, j = m, n
    links = []
    while i and j:
        links.append((i - 1, j - 1))
        d = a[i - 1, j - 1]
        v = a[i - 1, j] + penalty
        h = a[i, j - 1] + penalty
        if d <= min(v, h):
            i -= 1
            j -= 1
        elif v < h:
            i -= 1
        else:
            j -= 1
    assert i == 0 and j == 0
    return np.array(links[::-1]), float(a[m, n] / m)


def match(x, y):
    n = len(x)
    shift, edge = phase(x, y)
    b = np.roll(y, shift - edge, 0)
    cost = cdist(features(np.roll(x, -edge, 0)), features(b), "sqeuclidean")
    raw, error = trace(cost)
    i, j = raw.T
    # Average repeated matches, retaining strictly positive speed around
    # the full circle. A tiny slope keeps short hooks from disappearing.
    t = np.bincount(i, weights=j) / np.bincount(i)
    delta = gaussian_filter1d(t - np.arange(n), 0.68, mode="wrap") * 0.993
    warp = np.arange(n) + delta
    if min(np.diff(np.r_[warp, n + warp[0]])) <= 0:
        raise ValueError("phase folding")
    aligned = np.stack([np.interp(warp, np.arange(n), u, period=n) for u in b.T], axis=1)
    return np.roll(aligned, edge, 0), error


def metrics(path):
    p = resample(path, 72)
    area = signed_area(p)
    rms = np.sqrt(p.var(0).sum())
    return np.r_[
        p.mean(0),
        0.45 * p.min(0),
        0.45 * p.max(0),
        0.75 * rms,
        0.32 * np.sqrt(abs(area)),
        8 * np.sign(area),
    ]


def align(data, j, ids, rounds=1):
    ringlist = [data.standard(i, j) for i in ids]
    n = len(ids)
    # Comparison at a deliberately low resolution to find a typical center
    # *within* this topology. No center outline is needed after fitting.
    fields = np.zeros((n, 80, 80), np.float32)
    for f, rings in enumerate(ringlist):
        cv2.fillPoly(
            fields[f], [np.rint((p * 15 + 40) * 8).astype(np.int32) for p in rings], 1.0, shift=3
        )
        fields[f] = cv2.GaussianBlur(fields[f], (7, 7), 1.3)
    mat = fields.reshape(n, -1)
    mat /= np.maximum(np.linalg.norm(mat, axis=1, keepdims=True), 0.001)
    base = int((mat @ mat.sum(0)).argmax())
    ref = np.stack([metrics(r) for r in ringlist[base]])
    for k, rings in enumerate(ringlist):
        other = np.stack([metrics(r) for r in rings])
        indices, order = linear_sum_assignment(cdist(ref, other, "sqeuclidean"))
        assert np.array_equal(indices, np.arange(len(order)))
        ringlist[k] = [rings[i] for i in order]
    rings = []
    errors = []
    for batch in zip(*ringlist, strict=True):
        mean = np.median([length(p).sum() for p in batch])
        count = int(np.clip(8 * round(mean * 1.85), 28, 544))
        values = np.stack([resample(p, count) for p in batch])
        if rounds < 1:
            raise ValueError("alignment needs at least one pass")
        target = values[base]
        items = values
        for r in range(rounds):
            if r:
                target = resample(0.75 * np.median(items, 0) + 0.25 * items.mean(0), count)
            items = []
            scores = []
            for p in values:
                m, e = match(target, p)
                items.append(m)
                scores.append(e)
            items = np.stack(items)
        rings.append(items)
        errors.append(scores)
    return rings, np.array(errors).T, int(ids[base])


def reduce(curves, rank=7):
    # The inference table stores means and a shared set of deformation
    # directions, not full training paths. Keep at least one discarded
    # direction even for the sparsest clusters.
    m = curves.mean(0)
    a = (curves - m).reshape(len(curves), -1)
    ev, vec = np.linalg.eigh(a @ a.T)
    v = vec[:, ::-1]
    s = np.maximum(0.0, ev[::-1])
    keep = int(np.searchsorted(s.cumsum(), s.sum() * 0.985)) + 1
    dim = max(1, min(rank, keep, len(curves) - 2))
    projected = v[:, :dim].T @ a
    retained = float(s[:dim].sum() / max(s.sum(), 1.0e-7))
    return m, projected.reshape(dim, *m.shape), v[:, :dim], retained


def build(root, rounds=1, minimum=4):
    data = Data(root)
    folder = data.folder
    t = monotonic()
    out = folder / "bases"
    out.mkdir(exist_ok=True)
    summary = {}
    for j, c in enumerate(CHARS):
        records = []
        cases = Counter(map(tuple, data.shape[:, j]))
        for topo, freq in cases.most_common():
            if freq < minimum:
                continue
            ids = np.flatnonzero((data.shape[:, j] == topo).all(1))
            rings, errors, base = align(data, j, ids, rounds)
            x = np.concatenate(rings, axis=1)
            m, b, z, variance = reduce(x)
            numbers = [v.shape[1] for v in rings]
            tag = f"{ord(c):x}-{len(records)}"
            np.savez_compressed(
                out / (tag + ".npz"),
                center=m.astype("float32"),
                basis=b.astype("float32"),
                code=z.astype("float32"),
                n=numbers,
                ids=ids,
                error=errors.astype("float32"),
            )
            records.append(
                dict(
                    id=tag,
                    classes=ids.tolist(),
                    medoid=base,
                    n=numbers,
                    topology=list(map(int, topo)),
                    dim=len(b),
                    variance=variance,
                    loss=float(errors.mean()),
                )
            )
        if not records:
            raise ValueError(c)
        summary[c] = records
        print(
            c,
            len(records),
            records[0]["dim"],
            sum(records[0]["n"]),
            round(records[0]["loss"], 4),
            round(monotonic() - t, 1),
            flush=True,
        )
    cfg = dict(
        labels=CHARS,
        source=data.meta["n"],
        faces=PANEL["train"],
        letters=summary,
        rounds=rounds,
        minimum=minimum,
        registry=hash_of(folder / "sources.json"),
    )
    (folder / "basis.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--rounds", type=int, default=1)
    p.add_argument("--minimum", type=int, default=4)
    build(**vars(p.parse_args()))
