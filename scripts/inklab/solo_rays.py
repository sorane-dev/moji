"""Cache opposing edges inside a printed part before it is expanded.

Both sides are samples of real cubics. Pair identity, width, and color are
derived from a contextual fragment only. No target strokes are annotated.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json

import numpy as np
from scipy.sparse import diags

from cut_space import pairs
from cut_motion import axis_groups
from pieces_data import STYLES
from solo_data import load
from sources import ROOT, hash_of

RAYS = 192


def terms(item, n=RAYS):
    x = item["x"]
    j = item["adj"][:, 1]
    labels = np.column_stack([axis_groups(x[:, k], j) for k in range(2)])
    a, r, white, details = pairs(item, detail=True)
    u = details[1]
    z = diags(u[:, 0]) @ a[:, ::2] + diags(u[:, 1]) @ a[:, 1::2]
    z.eliminate_zeros()
    # At most two cubic evaluations per observation. Keep observations
    # in arclength order, subsampling long outlines deterministically.
    if len(r):
        keep = np.linspace(0, len(r) - 1, min(n, len(r)), dtype=int)
        z = z[keep].tocsr()
        u, r, white = u[keep], r[keep], white[keep]
        assert np.max(abs(z @ x - r[:, None] * u)) < 0.0001
    idx = np.zeros((n, 8), np.int16)
    values = np.zeros((n, 12), np.float32)
    counts = np.diff(z.indptr)
    assert (counts <= 8).all()
    row = np.repeat(np.arange(len(counts)), counts)
    col = np.arange(z.nnz) - z.indptr[row]
    idx[row, col] = z.indices
    values[row, col] = z.data
    values[: len(r), 8:] = np.c_[u, r, white]
    return labels.astype(np.int16), idx, values


def make(root, style):
    f, doc = load(root, style, "train")
    start = monotonic()
    p = root / "solo-data" / style
    counts = f["count"][:, 3]
    ptr = np.r_[0, counts.cumsum()]
    tag = np.empty_like(f["x"], dtype=np.int16)
    indices = np.empty((len(counts), RAYS, 8), np.int16)
    rows = np.empty((len(counts), RAYS, 12), np.float32)
    for i in range(len(counts)):
        take = slice(ptr[i], ptr[i + 1])
        tag[take], indices[i], rows[i] = terms({k: f[k][take] for k in ["x", "adj", "geo"]})
        if (i + 1) % 2000 == 0:
            print(style, i + 1, round(monotonic() - start, 1), flush=True)
    path = p / "rays.npz"
    np.savez(path, labels=tag, points=indices, rows=rows)
    meta = dict(
        sha=hash_of(path),
        source=doc["sha"],
        count=len(counts),
        observations=int((rows[:, :, 10] > 0).sum()),
        white=int(rows[:, :, 11].sum()),
    )
    path.with_suffix(".json").write_text(json.dumps(meta, indent=1) + "\n")
    print(style, meta["observations"], round(monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", choices=STYLES, required=True)
    a = p.parse_args()
    make(a.root, a.style)
