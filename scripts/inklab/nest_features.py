"""Features of the donor and of the layout tree. No target fields here."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import numpy as np

from nest_tree import LIMIT, LEAF, FLAGS, axis, slot, plan
from nest_data import Data
from nest_flux import integrate
from pieces_data import STYLES
from sources import ROOT, hash_of

N = 48
EYE = np.eye(LEAF + 1, dtype=np.float32).tolist()
EDGES = 16


def impression(xy, op, box, n=N):
    v = (xy - box[:2]) / (box[2:] - box[:2])
    return integrate(v[None], op[None], n=n, steps=8)[0].clip(0, 1)


def observe(xy, op, inventory, style):
    _, role, support, quality, *info = inventory
    box = np.array(info[:4], np.float32) * 0.001
    wide, high = box[2:] - box[:2]
    ink = float(info[4]) * 1.0e-6
    field = impression(xy, op, box)
    stats = [
        float(style) * 2 - 1,
        *EYE[int(role)],
        *list((box - 0.5) * 1.6),
        min(1.0, np.log(support + 1) * 0.21),
        np.clip(quality, -2, 1),
        ink * 6,
        ink / (wide * high),
        np.log1p((op & 2).sum()) * 0.38 - 1,
        np.log1p((op & 4).sum()) * 0.40 - 0.5,
        (op == 1).mean(),
        np.log((wide + 0.02) / (high + 0.02)) * 0.5,
    ]
    summary = []
    for im in [field, field.T]:
        prof = im.mean(0)
        # Occupancy and black/white transitions across the field, including
        # the two design boundaries. Integration over the transverse axis.
        trans = np.abs(np.diff(im, axis=0, prepend=0.0, append=0.0)).sum(0) * 0.5
        summary.extend(
            [
                prof.std() * 2,
                trans.mean() * 0.43,
                trans.std() * 0.75,
                prof.mean() / (trans.mean() + 0.01) * 2,
            ]
        )
        summary.extend((trans.reshape(6, -1).mean(1) * 0.42 - 0.72).tolist())
    image = (field.reshape(6, N // 6, 6, N // 6).mean((1, 3)) - 0.38) * 1.8
    f = np.asarray([*stats, *summary, *image.ravel()], np.float32)
    assert len(f) == 80 and np.isfinite(f).all()
    return f


def guide(role, box, part):
    """A fixed baseline. Reuse the space of the matching role within
    its parent, otherwise fill the neutral cell with modest sidebearings.
    """
    _, r, _, tile, path = part
    parent = list(tile)
    op, j = path[-1]
    d = axis(op)
    v = tile[d + 2] - tile[d]
    parent[d] -= j * v
    parent[d + 2] = parent[d] + v * (2 + int(op in "⿲⿳"))
    dim = [tile[2] - tile[0], tile[3] - tile[1]]
    q = [parent[u] + box[u] * (parent[u + 2] - parent[u]) for u in range(2)]
    q.extend([parent[u] + box[u + 2] * (parent[u + 2] - parent[u]) for u in range(2)])
    if role != r:
        q = [tile[u] + 0.067 * dim[u] for u in range(2)] + [
            tile[u + 2] - 0.067 * dim[u] for u in range(2)
        ]
    return [(q[0] + q[2]) * 0.5, (q[1] + q[3]) * 0.5, q[2] - q[0], q[3] - q[1]]


def structure(parts, choices):
    k = len(parts)
    tokens = np.zeros((LIMIT, 38), np.float32)
    links = np.zeros((LIMIT, LIMIT, EDGES), np.float32)
    baseline = np.zeros((LIMIT, 4), np.float32)
    for i, (x, c) in enumerate(zip(parts, choices, strict=True)):
        name, role, mask, box, path = x
        b = guide(int(c[1]), c[4:8] * 0.001, x)
        parent = slot(*path[-2]) if len(path) > 1 else LEAF
        tokens[i] = [
            *EYE[role][:-1],
            *EYE[parent],
            *[(mask >> u) & 1 for u in range(4)],
            *[(v - 0.5) * 2 for v in box],
            *[(v - 0.5) * 2 for v in b],
            len(path) - 1,
            k * 0.5 - 1,
            float(role == c[1]),
            (sum(z[0] == name for z in parts) - 1) * 0.5,
            sum(FLAGS[role]) * 0.5,
        ]
        baseline[i] = b
        for j, y in enumerate(parts):
            _, _, _, dst, other = y
            same = 0
            while same < min(len(path), len(other)) and path[same] == other[same]:
                same += 1
            delta = [a - b for a, b in zip(box, dst)]
            ori = [0, 0, 0, 0]
            if i != j:
                ori[axis(path[same][0]) + (2 if path[same][1] < other[same][1] else 0)] = 1
            shared = [min(box[u + 2], dst[u + 2]) - max(box[u], dst[u]) for u in (0, 1)]
            links[i, j] = [
                *ori,
                i == j,
                name == y[0],
                same,
                len(path) - same,
                len(other) - same,
                *delta,
                *shared,
                abs(i - j) * 0.5,
            ]
    return tokens, links, baseline


def build(root, style):
    t = monotonic()
    d = Data(root, style)
    a = [observe(*d.get(int(key[0])), key, d.index) for key in d.inventory]
    print("profiles", style, len(a), round(monotonic() - t, 1))
    info = []
    for i, row in enumerate(d.records):
        parts = plan(d.tree(i))
        slots = [d.place[x] for x in row[4 : 4 + len(parts)]]
        tokens, links, base = structure(parts, d.inventory[slots])
        slot_ids = slots + [-1] * (LIMIT - len(parts))
        info.append((slot_ids, tokens, links, base))
    out = d.path / "features.npz"
    ix, tokens, links, base = map(np.stack, zip(*info))
    np.savez(
        out,
        classes=ix.astype(np.int32),
        tokens=tokens,
        links=links.astype(np.float16),
        base=base,
        profiles=np.asarray(a),
    )
    (d.path / "features.json").write_text(
        json.dumps({"features": hash_of(out), "data": d.stamp}) + "\n"
    )
    print(style, len(ix), tokens.shape, round(monotonic() - t, 2))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--style", choices=STYLES, required=True)
    args = parser.parse_args()
    build(args.root, args.style)
