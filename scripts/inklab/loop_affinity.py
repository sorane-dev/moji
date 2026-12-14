"""Compare CFF paths as paths, not as bounding boxes of components.

The two neighbourhoods are (1) matching loops across compounds with one
symbol in common and (2) the spatial distribution of loops for a layout,
irrespective of the component identities. No segmentation inputs.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
from time import monotonic

import numpy as np
from scipy.spatial import cKDTree

from loop_data import Loops, Corpus
from pieces_data import STYLES
from sources import ROOT, hash_of
from tree_ridge import Vocabulary, MAX
from ids_tree import OPS

COARSE = 48
NEIGHBORS = 24


def signatures(data):
    starts = data.loop[:-1]
    lengths = np.diff(data.loop)
    m = np.flatnonzero(data.anchor)
    n = len(starts)
    k = np.searchsorted(m, starts)
    sizes = np.diff(np.r_[k, len(m)])
    assert (sizes >= 1).all()
    d = np.diff(np.r_[m, len(data.coords)])
    assert np.isin(d, [1, 3]).all()
    end = m + d
    end[np.r_[k[1:] - 1, len(m) - 1]] = starts
    x = data.coords[m].astype(np.float32)
    y = data.coords[end].astype(np.float32)
    dx, dy = (y - x).T
    flag = np.select(
        [d == 3, dy == 0, dx == 0], [7, np.where(dx >= 0, 1, 2), np.where(dy >= 0, 3, 4)], default=5
    ).astype(np.uint8)
    # Orientation and signed area from the cubic at 1/4-step resolution.
    # Very small holes are still real contours in the design.
    curve = d == 3
    ids = np.flatnonzero(curve)
    area = x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0]
    a, b = x[ids], y[ids]
    p = data.coords[m[ids] + 1].astype("float32")
    q = data.coords[m[ids] + 2].astype("float32")
    first = a
    total = 0.0
    for t in [0.25, 0.5, 0.75, 1.0]:
        last = a * (1 - t) ** 3 + p * 3 * t * (1 - t) ** 2 + q * 3 * t * t * (1 - t) + b * t**3
        total = total + (first[:, 0] * last[:, 1] - first[:, 1] * last[:, 0])
        first = last
    area[ids] = total
    mass = np.add.reduceat(area, k) / 2.0
    positive = mass > 0
    # Lexicographic cyclic key of the verb string, excluding the start
    # index and all positions. A line on either axis carries its direction.
    codes = {}
    types = np.empty(n, np.int32)
    shift = np.empty(n, np.int32)
    for j, (i, count) in enumerate(zip(k, sizes, strict=True)):
        raw = flag[i : i + count].tobytes()
        turns = raw + raw
        t = min(range(count), key=lambda o: turns[o : o + count])
        key = turns[t : t + count] + bytes((int(positive[j]),))
        types[j] = codes.setdefault(key, len(codes))
        shift[j] = m[i + t] - starts[j]
    lo = np.minimum.reduceat(x, k, axis=0)
    hi = np.maximum.reduceat(x, k, axis=0)
    center = 0.5 * (lo + hi)
    width = hi - lo
    box = np.c_[lo, hi]
    glyph = np.repeat(np.arange(len(data.rows), dtype=np.int32), np.diff(data.glyph))
    f = np.c_[
        np.log1p(sizes),
        np.log1p((lengths - sizes) / 2),
        np.log1p(np.add.reduceat((dx == 0) * 1.0, k)),
        np.log1p(np.add.reduceat((dy == 0) * 1.0, k)),
    ].astype(np.float32)
    print("loops, unique, top", n, len(codes), Counter(types.tolist()).most_common(5), flush=True)
    return dict(
        kind=types,
        shift=shift,
        owner=glyph,
        area=mass,
        bbox=box,
        center=center,
        extent=width,
        counts=f,
        anchors=sizes.astype("int16"),
    )


def local(d, layout, siblings=COARSE):
    z = np.c_[
        (d["center"] - 500) / 175.0,
        d["extent"] / 270.0,
        d["counts"][:, 0] * 0.33,
        np.sign(d["area"]) * 0.8,
    ]
    # The location prior is estimated separately in each operator.
    ix = np.zeros((len(z), siblings), np.int32)
    w = np.zeros((len(z), siblings), np.float32)
    for op in np.unique(layout):
        if op == 0:
            continue
        ids = np.flatnonzero(layout == op)
        rows = z[ids]
        tree = cKDTree(rows)
        for b in range(0, len(ids), 8192):
            subset = ids[b : b + 8192]
            dist, nearest = tree.query(z[subset], k=min(len(rows), siblings + 8))
            if dist.ndim == 1:
                continue
            matches = ids[nearest]
            ok = d["owner"][matches] != d["owner"][subset, None]
            w0 = np.exp(-(dist**2) / 0.55) * ok
            take = min(w0.shape[1], siblings)
            w[subset, :take] = w0[:, :take]
            ix[subset, :take] = matches[:, :take]
    return ix, w


def recurrence(d, reg, data, seed, limit=NEIGHBORS):
    # Every other compound in a group contributes at most once per
    # destination path. Match the best path (possibly a hole) within it.
    size = len(d["area"])
    rng = np.random.default_rng(seed)
    source = np.full((size, MAX, limit), -1, np.int32)
    affin = np.zeros(source.shape, np.float32)
    occ = np.zeros((size, MAX), np.int16)
    width = d["extent"]
    common = np.c_[
        d["center"] / 96.0,
        width / 145.0,
        np.log1p(width / 45.0) * 1.1,
        np.log1p(np.abs(d["area"]) / 180.0) * 0.50,
    ].astype(np.float32)
    structure = d["counts"] * np.array([2.0, 0.60, 0.50, 0.50], np.float32)
    positive = d["area"] > 0

    def compare(i, j):
        p = common[i] - common[j]
        v = structure[i] - structure[j]
        layout = np.einsum("ij,ij->i", p, p)
        conflict = np.einsum("ij,ij->i", v, v)
        match = d["kind"][i] == d["kind"][j]
        sim = np.exp(-0.58 * layout - 0.88 * conflict) * np.where(match, 1.0, 0.34)
        sim[positive[i] != positive[j]] = 0.0
        return sim

    parts = []
    group = []
    row = []
    offset = 0

    def flush():
        nonlocal offset
        if not offset:
            return
        a = np.concatenate(parts)
        sizes = np.concatenate(group)
        flat = np.concatenate(row)
        starts = np.r_[0, np.cumsum(sizes)[:-1]]
        target = np.repeat(flat // (MAX * limit), sizes)
        sim = compare(target, a)
        high = np.maximum.reduceat(sim, starts)
        kept = np.flatnonzero(sim == np.repeat(high, sizes))
        # Ties from the same query and the same donor prefer the first path.
        take = kept[np.searchsorted(kept, starts)]
        source.ravel()[flat] = a[take]
        affin.ravel()[flat] = high
        parts.clear()
        group.clear()
        row.clear()
        offset = 0

    lengths = np.diff(data.glyph)
    for (op, pos, name), items in reg.groups.items():
        n = len(items)
        if n <= 1:
            continue
        ids = np.array(items, np.int32)
        # Circular samples provide equal degree and exclude the query.
        rng.shuffle(ids)
        count = min(n - 1, limit)
        for b in range(0, n, 110):
            indexes = np.arange(b, min(b + 110, n))
            seq = ids[indexes]
            ext = ids[(indexes[:, None] + np.arange(1, count + 1)) % n]
            j = np.repeat(np.arange(len(seq)), lengths[seq])
            points = np.concatenate([np.arange(data.glyph[i], data.glyph[i + 1]) for i in seq])
            occ[points, pos] = count
            q = ext[j].ravel()
            dims = lengths[q].astype(np.int64)
            ends = dims.cumsum()
            size = int(ends[-1])
            ix = np.repeat(data.glyph[q] - ends + dims, dims) + np.arange(size)
            parts.append(ix.astype(np.int32))
            group.append(dims)
            row.append(((points[:, None] * MAX + pos) * limit + np.arange(count)).ravel())
            offset += size
            if offset >= 750000:
                flush()
    flush()
    assert np.all((source >= 0).sum(2) == occ)
    return source, affin, occ


def prepare(root, style):
    t = monotonic()
    b = Corpus(root)
    data = Loops(root, style, b)
    reg = Vocabulary(data.rows)
    dest = root / "loop-data" / style
    table = np.load(root / "tree-effects/table.npz")
    assert np.array_equal(table["counts"], reg.count)
    assert np.array_equal(
        table["head"],
        np.array([0 if isinstance(f, str) else 1 + OPS.index(f[0]) for f in reg.forms]),
    )
    d = signatures(data)
    print(style, "shape", round(monotonic() - t, 1), flush=True)
    d["layout"] = table["head"][d["owner"]]
    d["links"] = table["links"][d["owner"], 1:]
    d["prior_index"], d["prior_weight"] = local(d, d["layout"])
    print(style, "local", round(monotonic() - t, 1), flush=True)
    d["index"], d["weight"], d["occasions"] = recurrence(d, reg, data, 457_106)
    print(style, "recurrences", round(monotonic() - t, 1), flush=True)
    file = dest / "affinity.npz"
    np.savez(file, **d)
    info = dict(data=data.stamp, sha=hash_of(file), neighbors=NEIGHBORS, prior=COARSE)
    (dest / "affinity.json").write_text(json.dumps(info, indent=1) + "\n")
    print(style, info, round(monotonic() - t, 1), flush=True)


def load(data, root):
    p = root / "loop-data" / data.style
    meta = json.loads((p / "affinity.json").read_text())
    assert data.stamp == meta["data"] and hash_of(p / "affinity.npz") == meta["sha"]
    with np.load(p / "affinity.npz") as z:
        return dict(z)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", required=True, choices=STYLES)
    a = p.parse_args()
    prepare(a.root, a.style)
