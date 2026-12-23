"""Closed-loop stroke continuity trials on whole, held-back glyphs.

For a genuine pair of separated strokes, a candidate replaces both by a
single line. A second, synthetic arm splits a known line in two. The decision
network only sees a proposed continuous stroke, its surroundings, a mask of
the disputed interval and an independent reference. The shape and terminal
codes used to *simulate* a break are deliberately invisible to the network.
"""

import argparse
import math
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from metrics import save_json
from outline import compile_otf
from prepare import digest
from scale_data import teach
from terminal_data import DATA, SCALES, crop, params, source

SEED = 199857
LENGTH = 27
GAP = (0.0, 34.0)
TOL = 9.0
MAX_SLOPE = 0.25
CHUNK = 112
SETS = ("train", "validation", "test", "confirm", "reserve512", "peer", "gj")
LIMIT = 4


@dataclass(frozen=True)
class Run:
    i: int
    axis: int
    u: float
    v: float
    y: float
    z: float
    pen: str

    @property
    def length(self):
        return self.v - self.u

    def point(self, a):
        q = self.y + (self.z - self.y) * (a - self.u) / self.length
        return (a, q) if not self.axis else (q, a)


def parse(pen, i):
    fields = pen.split(":")
    kind = int(fields[0]) % 100
    if kind not in (1, 2, 3, 6, 7) or len(fields) not in (7, 9, 11):
        return None
    xy = list(zip(map(float, fields[3::2]), map(float, fields[4::2]), strict=True))
    if not all(math.isfinite(w) for p in xy for w in p):
        raise ValueError("non-finite stroke point")
    x, y = xy[0]
    u, v = xy[-1]
    axis = int(abs(v - y) > abs(u - x))
    a, b = ([p[k] for p in xy] for k in (axis, 1 - axis))
    length = a[-1] - a[0]
    if (
        length < 5
        or max(b) - min(b) > MAX_SLOPE * length + 1
        or min(a) < a[0] - 2
        or max(a) > a[-1] + 2
    ):
        return None
    return Run(i, axis, a[0], a[-1], b[0], b[-1], pen)


def link(a, b):
    gap = b.u - a.v
    span = b.v - a.u
    if (
        b.axis != a.axis
        or not GAP[0] <= gap <= GAP[1]
        or span < LENGTH
        or abs(a.z - b.y) > TOL
        or abs(b.z - a.y) > MAX_SLOPE * span
    ):
        return None

    def deviation(q, t):
        return abs(a.y + (b.z - a.y) * (q - a.u) / span - t)

    if max(deviation(a.v, a.z), deviation(b.u, b.y)) > TOL:
        return None
    left = a.pen.split(":")
    right = b.pen.split(":")
    tail = right[2]
    if int(tail) % 100 not in (0, 2, 4, 5, 7, 8, 12, 13, 23, 24, 32):
        return None
    merged = ":".join(["1", left[1], tail, *left[3:5], *right[-2:]])
    return merged


def pairs(nodes):
    return [
        (a, b, join) for a in nodes for b in nodes if (join := link(a, b)) is not None
    ]


def replace(program, i, j, stroke):
    pens = program.split("$")
    if i == j or not 0 <= min(i, j) <= max(i, j) < len(pens):
        raise ValueError("bad stroke indices")
    return "$".join(
        (stroke if k == i else p)
        for k, p in enumerate(pens)
        if k != j and (k != i or stroke)
    )


def split(run, program, rng, hard=False):
    # The held-back hard arm also jitters each cut endpoint perpendicular
    # to the stroke. No coordinates from the original are used to rejoin it.
    length = run.length
    max_gap = min(GAP[1], length - 13)
    gap = rng.uniform(1, max_gap)
    u = rng.uniform(run.u + 6, run.v - gap - 6)
    positions = [list(run.point(pos)) for pos in (u, u + gap)]
    for p in positions:
        if hard:
            p[1 - run.axis] += rng.uniform(-3.8, 3.8)
    x, y = ([f"{v:.1f}" for v in z] for z in positions)
    fields = run.pen.split(":")
    left = ":".join(
        ["1", fields[1], str(int(rng.choice((0, 2, 32)))), *fields[3:5], *x]
    )
    right = ":".join(
        ["1", str(int(rng.choice((0, 2, 22)))), fields[2], *y, *fields[-2:]]
    )
    pens = program.split("$")
    pens[run.i : run.i + 1] = [left, right]
    a, b = parse(left, run.i), parse(right, run.i + 1)
    if not a or not b:
        return None
    merged = link(a, b)
    if merged != run.pen:
        return None
    return "$".join(pens), a, b, merged


def record(index, before, a, b, joined, flag):
    x1, y1 = a.point(a.v)
    x2, y2 = b.point(b.u)
    line = replace(before, a.i, b.i, joined)
    context = replace(before, a.i, b.i, None)
    return (
        {
            "master": index,
            "i": a.i,
            "j": b.i,
            "axis": a.axis,
            "kind": flag,
            "joined": joined,
            "from": [a.pen, b.pen],
            "span": [x1, y1, x2, y2],
            "gap": b.u - a.v,
        },
        line,
        context,
    )


def stream(lines, part):
    rng = np.random.default_rng(SEED + SETS.index(part))
    for i, program in enumerate(lines):
        if len(program.split("$")) < 3:
            continue
        nodes = [
            r
            for j, p in enumerate(program.split("$"))
            if (r := parse(p, j)) is not None
        ]
        trials = pairs(nodes)
        if part == "train" and len(trials) > LIMIT:
            trials = [
                trials[j] for j in sorted(rng.choice(len(trials), LIMIT, replace=False))
            ]
        for a, b, t in trials:
            yield record(i, program, a, b, t, "natural")
        if part == "gj":
            continue
        eligible = [p for p in nodes if p.length >= LENGTH and p.pen.startswith("1:")]
        rng.shuffle(eligible)
        for hard in [bool(rng.integers(2))] if part == "train" else [False, True]:
            for item in eligible:
                result = split(item, program, rng, hard)
                if not result:
                    continue
                q = record(i, *result, "shift" if hard else "cut")
                if q[1] != program:
                    raise ValueError("split does not round-trip")
                yield q
                break


def disputed(spans, s):
    endpoints = spans.reshape(-1, 2, 2) * s / 200.0
    mid = np.rint(endpoints.mean(axis=1))
    local = endpoints - mid[:, None]
    axis = local[:, 1] - local[:, 0]
    bins = np.arange(48) - 23.5
    yy, xx = np.meshgrid(bins, bins, indexing="ij")
    x = xx[None] - local[:, 0, 0, None, None]
    y = yy[None] - local[:, 0, 1, None, None]
    t = (
        (x * axis[:, 0, None, None] + y * axis[:, 1, None, None])
        / np.maximum(1e-6, (axis**2).sum(1))[:, None, None]
    ).clip(0, 1)
    dist = (x - axis[:, 0, None, None] * t) ** 2 + (y - axis[:, 1, None, None] * t) ** 2
    return np.rint(255 * np.exp(-dist / (2 * (0.018 * s) ** 2))).astype(np.uint8)


def tile(trials, deps, guide):
    records = [t[0] for t in trials]
    lines = [line for _, a, b in trials for line in (a, b)]
    images, _, clips = compile_otf(
        {"glyphs": lines, "weight": 400, "dependencies": deps}, SCALES
    )
    ids = np.array([r["master"] for r in records])
    spans = np.array([r["span"] for r in records])
    x, y = spans.reshape(-1, 2, 2).mean(1).T
    good = np.ones(len(ids), bool)
    views = []
    for s in SCALES:
        for j in clips[s]:
            good[(j - 1) // 2] = False
        views.extend(
            [
                crop(images[s][::2], x, y),
                disputed(spans, s),
                crop(images[s][1::2], x, y),
                crop(guide[s][ids], x, y),
            ]
        )
    return np.stack(views, 1), good


def config(root, part):
    return {
        "source": params(root, part)
        if part not in ("peer",)
        else digest(root / "peer/manifest.json"),
        "part": part,
        "seed": SEED,
        "length": LENGTH,
        "gap": list(GAP),
        "lateral": TOL,
        "slope": MAX_SLOPE,
        "cap": LIMIT,
    }


def process(root, part, report):
    from collections import Counter

    start = monotonic()
    rows, programs, deps, font = source(root, part)
    if report:
        counts = Counter()
        ids = set()
        for r, _, _ in stream(programs, part):
            counts[r["kind"], r["axis"]] += 1
            if r["kind"] == "natural":
                ids.add(r["master"])
        print(part, len(ids), counts, flush=True)
        return
    dest = root / "joins" / part
    dest.mkdir(parents=True, exist_ok=False)
    teacher = Master(font, rows)
    guide = {s: teach(teacher, s) for s in SCALES}
    records = []
    from itertools import batched

    with (dest / DATA).open("xb") as f:
        for group in batched(stream(programs, part), CHUNK):
            data, valid = tile(group, deps, guide)
            data.tofile(f)
            for (r, _, _), ok in zip(group, valid, strict=True):
                records.append({**r, "valid": bool(ok)})
            if len(records) % (CHUNK * 24) == 0:
                print(part, len(records), round(monotonic() - start, 1), flush=True)
    t = dest / "indices.tsv"
    y = np.array(
        [
            [i, v["axis"], int(v["kind"] != "natural")]
            for i, v in enumerate(records)
            if v["valid"]
        ]
    )
    np.savetxt(t, y, fmt="%d", delimiter="\t")
    save_json(
        dest / "data.json",
        {
            "config": config(root, part),
            "data": digest(dest / DATA),
            "labels": digest(t),
            "masters": [v["id"] for v in rows],
            "rows": records,
        },
    )
    print(part, len(records), len(y), round(monotonic() - start, 1), flush=True)


def dataset(root, part):
    dest = root / "joins" / part
    doc = read(dest / "data.json")
    if (
        doc["config"] != config(root, part)
        or doc["data"] != digest(dest / DATA)
        or doc["labels"] != digest(dest / "indices.tsv")
    ):
        raise ValueError("changed stroke continuity examples")
    rows = doc["rows"]
    raw = np.memmap(dest / DATA, np.uint8, mode="r", shape=(len(rows), 8, 48, 48))
    return raw, rows, doc["masters"]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("parts", choices=SETS, nargs="+")
    p.add_argument("--counts", action="store_true")
    a = p.parse_args()
    for k in a.parts:
        process(a.root, k, a.counts)
