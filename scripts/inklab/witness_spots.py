"""Local evidence for differential proofs, before seeing any test targets.

A detector trained on synthetic examples can learn to look at the wrong
part of the letter. Check this on genuine proposals. Mark a tile only if it
could contain at least two pixels of one-sided, non-neighboring ink.
"""

from pathlib import Path
from argparse import ArgumentParser
import json
from time import monotonic

import cv2
import numpy as np

from sources import ROOT, hash_of
from pieces_data import STYLES

RADIUS = 2.5
INK = 2 / 16
POLICY = dict(radius=RADIUS, density=INK, grid=16, version=1)


def read(path):
    return json.loads(path.read_text())


def cell(v):
    return v.reshape(-1, 16, 4, 16, 4).mean((2, 4), dtype=np.float32)


def gap(x):
    # Distance to black ink, measured on the 64-square proof.
    return np.stack(
        [
            cv2.distanceTransform((a < 128).astype("u1"), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
            for a in x
        ]
    )


def sheet(x):
    y = x.astype("f") / 255.0
    return y, gap(x), cell(y)


def separated(a, b, r=RADIUS):
    x, d, _ = a
    y, e, _ = b
    return np.stack([cell(y * (d > r)), cell(x * (e > r))], -1)


def targets(root, pack, split):
    # Scoring only. Compare both real candidates against the withheld design.
    from tree_data import Corpus

    info = read(pack / (split + ".json"))
    file = pack / (split + ".npz")
    assert info["sha"] == hash_of(file)
    db = Corpus(root)
    with np.load(file) as z:
        ix = z["ids"]
        assert info["letters"] == "".join(db.rows[split][i][0] for i in ix)
        y = db.ink(split)[ix, ..., 0]
        samples = z["images"][:, :2]
    out = []
    for k in range(len(STYLES)):
        goal = sheet(
            np.stack([cv2.resize(p, (64, 64), interpolation=cv2.INTER_AREA) for p in y[:, k]])
        )
        out.append(np.stack([separated(sheet(v), goal) for v in samples[k]], 1))
    return np.stack(out) >= INK


def both(a):
    return np.stack([a, a], -1)


def wide(a):
    return np.broadcast_to(a.mean((1, 2), keepdims=True), a.shape)


def front(seq, kind, cut):
    a = seq[0]
    x, d, m = a
    possible = np.stack([cell(d > RADIUS), m], -1)
    # These conditions depend on the candidate alone. If even an all-black
    # reference cannot supply this much missing ink, no highlight is needed.
    ok = possible >= INK
    coords = np.linspace(-1, 1, 16, dtype="f")
    grid = np.broadcast_to(coords[None, None, :, None], possible.shape)
    f = [
        possible,
        both(m),
        wide(both(m)),
        grid,
        grid.transpose(0, 2, 1, 3),
        np.broadcast_to(np.array([0, 1], dtype="f"), possible.shape),
    ]
    flags = np.ones_like(possible)
    f.extend([flags * kind, flags * cut, both(cell(d.clip(0, 8)) * 0.125)])
    views = seq[1:]
    # The first three are the other vector proposals. Last four are softer
    # predictions of ink, with variable reliability for different characters.
    for b in views:
        f.append(both(b[2]))
    for radius in (1.0, RADIUS, 4.0):
        obs = np.stack([separated(a, b, radius) for b in views])
        if radius == RADIUS:
            raw = obs.mean(0)
            f.extend(obs)
            f.extend(wide(q) for q in obs)
        for bins in (obs[:3], obs[3:]):
            f.extend([bins.mean(0), bins.max(0), bins.min(0)])
    return np.stack(f, -1).astype("f"), ok, raw


def guided(maps):
    a = maps.astype("f") / 255
    mean = a.mean(1)
    h = [mean, mean[..., ::-1], a.max(1), a.min(1)]
    for t in a.transpose(1, 0, 2, 3, 4):
        h.extend([t, wide(t)])
    near = np.stack([cv2.blur(row, (3, 3)) for row in mean])
    h.extend([near, wide(mean)])
    return np.stack(h, -1), mean


def path(entry, split, tag):
    return entry / (split + "-" + tag + ".npz")


def assemble(pack, out, split, deep):
    cv2.setNumThreads(1)
    start = monotonic()
    labels = read(pack / (split + ".json"))
    data = pack / (split + ".npz")
    assert labels["sha"] == hash_of(data)
    if deep:
        src = path(pack, split, "net")
        record = read(src.with_suffix(".json"))
        digest = record["sha"]
        assert hash_of(src) == digest and record["source"] == labels["sha"]
        with np.load(src) as z:
            tests = z["maps"]
    else:
        digest = labels["sha"]
        with np.load(data) as z:
            raw = z["images"]
        samples = {(k, j): sheet(raw[k, j]) for k in [0, 1] for j in range(4)}
    groups = []
    for side in (0, 1):
        entries = []
        for t in (0, 1):
            if deep:
                values = guided(tests[side, :, t])
            else:
                seq = [
                    samples[side, t],
                    samples[side, t ^ 1],
                    samples[side ^ 1, t],
                    samples[side ^ 1, t ^ 1],
                ]
                seq.extend(samples[s, q] for s in (side, side ^ 1) for q in (2, 3))
                values = front(seq, t, side)
            entries.append(values)
        groups.append([np.stack(v, 1) for v in zip(*entries, strict=True)])
    arrays = [np.stack(v) for v in zip(*groups, strict=True)]
    assert all(np.isfinite(a).all() for a in arrays)
    out.mkdir(exist_ok=True, parents=True)
    dest = path(out, split, "alerts" if deep else "shapes")
    names = ["data", "votes"] if deep else ["data", "valid", "votes"]
    np.savez(dest, **dict(zip(names, arrays, strict=True)))
    cfg = dict(
        letters=labels["letters"],
        source=digest,
        sha=hash_of(dest),
        fields=arrays[0].shape[-1],
        definition=POLICY,
    )
    dest.with_suffix(".json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")
    print(out, split, deep, arrays[0].shape, round(monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--pack", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--shapes", action="store_true")
    p.add_argument("--alerts", action="store_true")
    a = p.parse_args()
    if not (a.shapes or a.alerts):
        p.error("choose --shapes or --alerts")
    for split in ("val", "test"):
        for deep, active in enumerate((a.shapes, a.alerts)):
            if active:
                assemble(
                    a.pack or a.root / "witness-input",
                    a.out or a.root / "witness-spot",
                    split,
                    bool(deep),
                )
