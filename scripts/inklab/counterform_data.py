"""Paired vector training examples for revising the white between strokes.

Training targets are the native cubic points of a finished glyph. For each
layer, retrieve a different context with exactly the same cyclic commands
or average all the other contexts. Where a layer has no counterpart, keep
it as a lower-weight elastic denoising example and flag it. The guides are
the in-sample predictions from loop_prior (linear contributions leave out
the whole letter). No validation or test outline participates here.
"""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from elastic_axes import contact, coupled, imprint
from elastic_curves import polygon
from loop_data import reconstruct
from loop_flex import match, bend, loss
from loop_prior import open_guess
from loop_templates import Bank
from pieces_data import STYLES
from sources import ROOT, hash_of


def displace(x, rng, scale):
    # A stationary horizontal or vertical stem keeps its direction.
    out = x.copy()
    for j in (0, 1):
        grid = np.linspace(0, 128, 9)
        r = rng.standard_normal(9)
        r = r * 0.81 + (np.cumsum(r) - r.mean() * 4) * 0.17
        val = scale * (r * 0.77 + rng.normal(0, 0.58))
        val += rng.normal(0, scale * 0.85) * (grid - 64) / 64
        val = np.maximum.accumulate(grid * 0.50 + val) - grid * 0.50
        out[:, j] += np.interp(x[:, j], grid, val)
    return out


class Pairs:
    def __init__(self, bank):
        self.index = bank.templates
        self.data = bank.parts
        self.coord = self.data.data.coords
        self.tags = self.data.data.anchor
        self.table = self.index["table"]
        self.g = np.full((len(self.data.row), 3), -1, "int32")
        self.j = self.g.copy()
        self.points = np.zeros((len(self.data.row), 3), "int32")
        self.count = self.points.copy()
        self.sums = []
        for k, (p, i, o, n, m, j, t, s) in enumerate(self.table):
            ids = self.index["donor"][i : i + n]
            assert np.all(self.g[ids, s] == -1)
            self.g[ids, s] = k
            self.j[ids, s] = np.arange(n)
            self.points[ids, s] = m
            self.count[ids, s] = n
            x = self.index["point"][p : p + m * n].reshape(n, m)
            self.sums.append(self.coord[x].sum(0, dtype=np.int32) if n > 1 else None)

    def eligible(self, ids):
        op = np.array([ord(v[1][0]) for v in self.data.row])
        two = (self.data.links > 0).sum(1) == 2
        allowed = np.isin(op, [ord("⿰"), ord("⿱")])
        full = (self.g[:, :2] >= 0).all(1)
        mass = (self.data.ink[:, :2] > 1700).all(1)
        plausible = (self.data.confidence[:, :2] > 0.56).all(1) & (
            self.data.massloss[:, :2] < 0.41
        ).all(1)
        size = (self.points.sum(1) >= 18) & (self.points.sum(1) <= 392)
        valid = two & allowed & full & mass & plausible & size
        return ids[valid[ids]]

    def sample(self, r, s, rng):
        k, h = self.g[r, s], self.j[r, s]
        p, i, o, n, m, j, t, slot = self.table[k]
        assert slot == s and n > 0
        ids = self.index["point"][p : p + m * n].reshape(n, m)
        target = self.coord[ids[h]]
        tags = self.tags[ids[h]]
        if n == 1:
            mode = 0
            src = displace(target.astype(float) * 0.128, rng, rng.uniform(1.25, 3.4))
        elif n > 2 and rng.random() < 0.55:
            mode = 1
            src = (self.sums[k] - target) * (0.128 / (n - 1))
        else:
            mode = 2
            other = (h + rng.integers(1, n)) % n
            assert self.index["donor"][i + other] != r
            src = self.coord[ids[other]] * 0.128
        if mode and rng.random() < 0.30:
            src = displace(src, rng, rng.uniform(0.23, 1.4))
        ends = self.index["end"][o : o + j]
        paths = build(src, tags, ends)
        return dict(
            paths=paths, src=src, ends=ends, tags=tags, n=n, kind=mode, truth=target * 0.128
        )


def build(x, tags, ends):
    start = 0
    loops = []
    for j in ends:
        loops.append(reconstruct(x[start:j] / 0.128, tags[start:j]))
        start = j
    return loops


def arrange(parts, field, turn, trial):
    plane = field.astype("float32") / 255.0
    surface = contact(field)
    layers = [v["paths"] for v in parts]
    masks = [imprint(a).astype("float32") / 255.0 for a in layers]
    if trial:
        for i in np.argsort([part["n"] for part in parts]):
            other = masks[1 - i]
            for axis in (1, 0) if turn else (0, 1):
                strength = 1.0 + 1.32 * np.log(max(1, parts[i]["n"] - 1))
                z = match(masks[i], other, plane, axis, reach=18, sigma=1.32, rigidity=strength)
                altered = bend(layers[i], axis, z)
                press = imprint(altered).astype("float32") / 255.0
                if loss(plane, press, other) < loss(plane, masks[i], other):
                    layers[i] = altered
                    masks[i] = press
    draft = [coupled(x, surface, rounds=3)[0] for x in layers]
    points = [polygon(layer)[0] for layer in draft]
    masks = [imprint(layer) for layer in draft]
    return points, masks


def make(a):
    t = monotonic()
    source = Bank(a.root, a.style)
    cases = Pairs(source)
    col = STYLES.index(a.style)
    guide, ids = open_guess(a.root, "compose")
    pick = cases.eligible(ids)
    path = a.out or a.root / "counterform-data" / a.style
    path.mkdir(parents=True, exist_ok=True)
    rg = np.random.default_rng(a.seed + col)
    rg.shuffle(pick)
    if a.limit:
        pick = pick[: a.limit]
    print(
        a.style,
        len(pick),
        "rows",
        np.bincount(np.minimum(cases.count[pick, :2].ravel(), 5)),
        cases.points[pick].sum(),
        "points",
        round(monotonic() - t, 1),
        flush=True,
    )
    store = np.lib.format.open_memmap(
        path / "impressions.npy", mode="w+", dtype=np.uint8, shape=(len(pick), 2, 128, 128)
    )
    offset = [0]
    paths = []
    stats = []
    skipped = Counter()
    for i, row in enumerate(pick):
        turn = source.parts.row[row][1][0] == "⿱"
        rng = np.random.default_rng(a.seed + col * 500000 + int(row))
        try:
            parts = [cases.sample(row, s, rng) for s in (0, 1)]
            field = guide[row, col]
            vary = rng.random() < 0.82
            revised, masks = arrange(parts, field, turn, vary)
        except ValueError as e:
            if str(e) not in ("zero oriented area", "invalid cubic path 98"):
                raise
            skipped[str(e)] += 1
            continue
        if any(len(p["truth"]) != len(d) for p, d in zip(parts, revised, strict=True)):
            skipped["coincident"] += 1
            continue
        line = []
        for part, draft in zip(parts, revised, strict=True):
            flags = np.zeros(len(draft))
            flags[part["ends"] - 1] = 1
            pts = np.column_stack([draft, part["truth"], part["tags"], flags, part["src"]])
            line.append(pts.astype("float32"))
        z = np.vstack(line)
        shift = np.abs(z[:, :2] - z[:, 2:4])
        if not np.isfinite(z).all() or shift.max() > 48 or shift.mean() > 6:
            skipped["correspondence"] += 1
            continue
        j = len(stats)
        store[j] = masks
        paths.append(z)
        stats.append(
            [
                row,
                turn,
                len(line[0]),
                parts[0]["kind"],
                parts[1]["kind"],
                parts[0]["n"],
                parts[1]["n"],
                vary,
            ]
        )
        offset.append(offset[-1] + len(z))
        if j % 1400 == 0:
            print(i, j, skipped, round(monotonic() - t, 1), flush=True)
    store.flush()
    del store
    points = np.vstack(paths)
    rows = np.array(stats, np.int32)
    np.savez_compressed(
        path / "traces.npz", points=points, rows=rows, offset=np.array(offset, np.int64)
    )
    cfg = dict(
        seed=a.seed,
        style=a.style,
        patterns=source.record["sha"],
        tree=hash_of(a.root / "loop-data/compose.json"),
        records=len(rows),
        matched=int((rows[:, 3:5] > 0).sum()),
        points=len(points),
        omitted=skipped,
        before=np.quantile(np.abs(points[:, 6:8] - points[:, 2:4]), [0.5, 0.9, 0.98]).tolist(),
        after=np.quantile(np.abs(points[:, :2] - points[:, 2:4]), [0.5, 0.9, 0.98]).tolist(),
        traces=hash_of(path / "traces.npz"),
        masks=hash_of(path / "impressions.npy"),
    )
    (path / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    print(cfg, round(monotonic() - t, 1), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", required=True, choices=STYLES)
    p.add_argument("--seed", type=int, default=721678)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.limit and not a.out:
        p.error("use a separate destination for a partial run")
    cv2.setNumThreads(1)
    make(a)
