"""Context across white and ink for an integer, static TrueType outline.

The rays intersect chords between midpoint samples; the intersections are
features only. Curves in the output preserve every original quadratic flag.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from outline_data import FAMILIES, point_features, links, spin, unit, dot
from sources import ROOT


def rays(p, on, ends):
    prev, nxt = links(ends)
    a = unit(p - p[prev])
    b = unit(p[nxt] - p)

    def foot(k):
        return np.where(on[k, None], p[k], (p + p[k]) * 0.5)

    q = np.where(on[:, None], p, 0.25 * (foot(prev) + foot(nxt)) + 0.5 * p)
    norm = spin(unit(a + b))
    vec = q[nxt] - q
    length = np.linalg.norm(vec, axis=1)
    v = unit(vec)
    x = q[None, :, 0] - q[:, None, 0]
    y = q[None, :, 1] - q[:, None, 1]
    numerator = x * vec[:, 1] - y * vec[:, 0]
    i = np.arange(len(p))
    indices = []
    attr = []
    axis = np.eye(2, dtype="float32")
    for u in (norm, -norm, *[np.broadcast_to(direction, p.shape) for direction in (*axis, *-axis)]):
        ux = u[:, 0, None]
        uy = u[:, 1, None]
        det = ux * vec[:, 1] - uy * vec[:, 0]
        den = np.where(np.abs(det) < 0.001, np.float32(1), det)
        t = numerator / den
        f = (x * uy - y * ux) / den
        hit = (t > 0.6) & (t < 600) & (f >= 0) & (f < 1) & (np.abs(det) >= 0.001)
        hit[i, i] = False
        hit[i, prev] = False
        dist = np.where(hit, t, np.inf)
        k = dist.argmin(1)
        ok = hit[i, k]
        d = dist[i, k].clip(0, 600)
        # Encode the first crossing distance with more resolution near contact.
        feat = np.stack(
            [
                np.log1p(d) / 6.4,
                np.exp(-d / 12),
                np.exp(-d / 48),
                np.exp(-d / 150),
                f[i, k].clip(0, 1),
                dot(u, v[k]),
                dot(spin(u), v[k]),
                np.log1p(length[k]) / 6.5,
                on[k],
                on[nxt[k]],
                ok,
            ],
            1,
        )
        indices.append(np.where(ok, k, i))
        attr.append(np.where(ok[:, None], feat, 0))
    return np.stack(indices, 1), np.stack(attr, 1).astype("float32")


def integer_features(p, on, ends):
    p = np.rint(p).astype("float32")
    feat, base, _, _ = point_features(p, on, ends)
    index, edge = rays(p, on, ends)
    return feat, base, index, edge


def collect(job):
    root, name, split, force = job
    out = root / "graph" / name
    out.mkdir(exist_ok=True, parents=True)
    dest = out / (split + ".npz")
    if dest.exists() and not force:
        return
    folder = root / "outline" / name
    db = np.load(folder / (split + ".npz"))
    basex = np.rint(db["p"][:, 0])
    ids, ends, on = db["offset"], db["ends"], db["on"]
    inputs = []
    for i, j in zip(ids, ids[1:]):
        feat, base, ix, edge = integer_features(basex[i:j], on[i:j], ends[i:j])
        inputs.append(
            (feat.astype("float16"), base, ix.astype("int32") + int(i), edge.astype("float16"))
        )
    f, b, idx, edge = [np.concatenate(v) for v in zip(*inputs)]
    assert np.isfinite(edge).all() and np.isfinite(f).all()
    np.savez(dest, f=f, b=b, edge=edge, idx=idx)
    print(name, split, len(basex))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--force", action="store_true")
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    jobs = [(a.root, k, s, a.force) for k in FAMILIES for s in ("val", "test", "train")]
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        list(pool.map(collect, jobs))
