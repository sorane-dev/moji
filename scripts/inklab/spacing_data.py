"""Attachments and opposing edges around nearly touching strokes.

A ray that starts on another edge will skip that edge. In addition to six
rays, look for the nearest *different contour*, and the nearest segment in
the same contour away from local neighbors. These may include zero gaps.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import numpy as np

from align import labels
from outline_data import FAMILIES, links, spin, unit, dot
from sources import ROOT


def closest(p, on, ends, projection):
    prev, nxt = links(ends)
    i = np.arange(len(p))
    a = unit(p - p[prev])
    b = unit(p[nxt] - p)

    def foot(j):
        return np.where(on[j, None], p[j], 0.5 * (p + p[j]))

    q = np.where(on[:, None], p, 0.5 * p + 0.25 * (foot(prev) + foot(nxt)))
    normal = spin(unit(a + b))
    vec = q[nxt] - q
    length = np.linalg.norm(vec, axis=1)
    direction = unit(vec)
    x = q[None, :, 0] - q[:, None, 0]
    y = q[None, :, 1] - q[:, None, 1]
    ratio = (-(x * vec[:, 0] + y * vec[:, 1]) / np.maximum(1.0e-6, length**2)).clip(0.0, 1.0)
    x = x + ratio * vec[:, 0]
    y = y + ratio * vec[:, 1]
    d2 = x * x + y * y
    group = ends.cumsum() - ends
    same = group[:, None] == group[None, :]
    d2[:, length < 0.45] = np.inf
    for j in [prev[prev], prev, i, nxt]:
        d2[i, j] = np.inf
    ids = []
    planes = []
    for which in [False, True]:
        sq = np.where(same == which, d2, np.inf)
        k = sq.argmin(1)
        d = np.sqrt(sq[i, k]).clip(0, 600)
        ok = d < 320.0
        v = direction[k]
        n = spin(v)
        w = unit(np.stack([x[i, k], y[i, k]], 1))
        alignment = dot(normal, n)
        vx = q - q[k]
        dist = dot(vx, n)
        # Use the original eleven inputs, with an orientation-sensitive
        # entry and an indicator of equality in place of the longest scales.
        data = np.stack(
            [
                np.log1p(d) / 6.4,
                np.exp(-d / 12),
                np.exp(-d / 48),
                np.tanh(dist / 5.0),
                ratio[i, k],
                dot(w, v),
                alignment,
                np.log1p(length[k]) / 6.5,
                on[k],
                on[nxt[k]],
                ok,
            ],
            1,
        )
        ids.append(np.where(ok, k, i))
        planes.append(np.where(ok[:, None], data, 0))
    # Select a representative for each equality group in each coordinate.
    eq = p == p[nxt]
    pairs = eq[:, 0] + eq[:, 1].astype("int32") * 2
    eligible = projection[pairs]
    tie = []
    for j in [0, 1]:
        src = np.flatnonzero(eq[:, j] & eligible)
        tie.append(labels(len(p), src, nxt[src]))
    return np.stack(ids, 1), np.stack(planes, 1).astype("float32"), np.stack(tie, 1)


def policy(root, face):
    table = json.loads((root / "outline/alignment.json").read_text())[FAMILIES[face]]
    return np.array([False] + [table[str(i)]["follow"] for i in [1, 2, 3]])


def build(job):
    root, face, split, force = job
    folder = FAMILIES[face]
    path = root / "spacing" / folder / (split + ".npz")
    if path.is_file() and not force:
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    code = policy(root, face)
    with np.load(root / "outline" / folder / (split + ".npz")) as data:
        offset = data["offset"]
        x = data["p"][:, 0].round().astype("float32")
        on, ends = data["on"], data["ends"]
    rows = []
    for a, b in zip(offset, offset[1:]):
        ix, v, tie = closest(x[a:b], on[a:b], ends[a:b], code)
        rows.append(((ix + a).astype("int32"), v.astype("float16"), (tie + a).astype("int32")))
    ix, v, tie = map(np.concatenate, zip(*rows))
    assert np.isfinite(v).all()
    tmp = path.with_suffix(".write.npz")
    np.savez(tmp, idx=ix, edge=v, tie=tie)
    tmp.replace(path)
    print(
        folder,
        split,
        "nodes",
        len(x),
        "tied",
        int((tie != np.arange(len(x))[:, None]).sum()),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--force", action="store_true")
    a = parser.parse_args()
    jobs = [(a.root, i, s, a.force) for s in ["val", "test", "train"] for i in range(len(FAMILIES))]
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        list(pool.map(build, jobs))
