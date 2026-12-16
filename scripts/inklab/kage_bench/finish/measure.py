"""Paired tests on the *rendered* stroke, with every fallback retained.

An observation is fixed by the original stroke and the reference before
inference. Align each seam by translation only. Use the shorter of the two
available depths and retain direction and width. No fitting to the result.
"""

import json
from argparse import ArgumentParser
from functools import lru_cache

import numpy as np
from tip_arcs import FRAME
from tip_engine import unpack
from tip_labels import LABELS
from traces import sample_line

from .pairs import WEIGHTS
from .reference import HOME, THRESHOLD

NAMES = ["stock", "fixed", "context", "proposed"]
TESTS = ["distance", "corner", "detail", "area", "outline", "waviness", "referenceTurn"]


def targets(wide, groups):
    lookup = {}
    for name, w in WEIGHTS.items():
        tag = name + ("-extra" if wide else "")
        a = dict(np.load(HOME / (tag + ".npz")))
        for j, (cp, group, k, _, count) in enumerate(a["tag"]):
            if group not in groups:
                continue
            key = (chr(cp), w, int(a["pen"][j]), int(k), int(name == "biz"))
            assert key not in lookup
            turns = tuple(np.sign(a["sharp"][j, :count, 2]).astype(int))
            lookup[key] = (a["arc"][j], a["feat"][j, 2], turns, count)
    return lookup


def crop(poly, gate):
    # Return only the connected segment passing through the axial extreme.
    i = int(poly[:, 0].argmax())
    before = np.flatnonzero(poly[:i, 0] <= gate + 1e-4)
    after = np.flatnonzero(poly[i:, 0] <= gate + 1e-4)
    a = int(before[-1]) if len(before) else 0
    b = int(after[0] + i) if len(after) else len(poly) - 1
    out = poly[a : b + 1].copy()

    def cut(p, q):
        return (
            p + (q - p) * ((gate - p[0]) / (q[0] - p[0]))
            if abs(p[0] - gate) > 1e-4 and q[0] != p[0]
            else p
        )

    out[0] = cut(out[0], out[1])
    out[-1] = cut(out[-1], out[-2])
    out[:, 0] -= gate
    out[:, 1] -= 0.5 * (out[0, 1] + out[-1, 1])
    return out


def ink(points):
    x, y = points.T
    return abs(x @ np.roll(y, -1) - y @ np.roll(x, -1)) * 0.5


def printed(path, k, x):
    # For a multi-contour left hook, union the polygons of this stroke
    # alone. Never let an adjacent stroke substitute for the target stroke.
    best = None
    for ring in unpack(path):
        p = (ring.points - x[1:3]) @ FRAME[k]
        j = int(p[:, 0].argmax())
        if p[j, 0] < -12.0 or p[:, 0].min() > -x[3] + 1.0:
            continue
        body = np.flatnonzero(p[:, 0] < -x[3] + 0.05)
        if not len(body):
            continue
        order = (np.arange(len(p) + 1) + body[0]) % len(p)
        v = p[order]
        points = crop(v, -x[3])
        if len(points) < 3 or points[0, 1] <= points[-1, 1]:
            continue
        # Exact incoming/outgoing unit directions at native Joins. Ignore
        # collapsed segments introduced when serializing the SVG.
        c = ring.controls
        delta = np.diff(c, axis=1)
        valid = np.linalg.norm(delta, axis=2) > 1e-5
        r = np.arange(len(c))
        before = np.roll(delta[r, 2 - valid[:, ::-1].argmax(1)], 1, axis=0)
        after = delta[r, valid.argmax(1)]
        turn = np.arctan2(
            before[:, 0] * after[:, 1] - before[:, 1] * after[:, 0],
            np.sum(before * after, 1),
        )
        pos = (c[:, 0] - x[1:3]) @ FRAME[k]
        j0 = int(np.argmax(v[:, 0]))
        active = v[:, 0] > -x[3] + 1.0
        take = np.zeros(len(c), bool)
        a = np.flatnonzero(~active[:j0])[-1]
        b = j0 + np.flatnonzero(~active[j0:])[0]
        use = ring.time[order[a + 1 : b]]
        take[use[use % 1 == 0].astype(int)] = True
        idx = np.roll(np.arange(len(c)), -int(ring.time[order[a]]))
        sharp = idx[take[idx] & (np.abs(turn[idx]) > THRESHOLD)]
        tags = []
        last = None
        for t in sharp:
            if last is not None and np.linalg.norm(pos[t] - last) < 0.7:
                continue
            tags.append(int(np.sign(turn[t])))
            last = pos[t]
        score = abs(p[j, 0]) + abs((points[0, 1] - points[-1, 1]) - x[4])
        if best is None or score < best[0]:
            best = (score, sample_line(points, 97), tuple(tags))
    if best is None:
        raise ValueError("cannot find source seam")
    return best[1:]


def detail(k, points):
    if k == 0:
        return float(-points[:, 1].min())
    if k == 3:
        return float(points[:, 1].max())
    # Transverse ink extent 25 units back from the axial extreme.
    a, b = points[:-1], points[1:]
    x = points[:, 0].max() - 25
    take = (a[:, 0] <= x) != (b[:, 0] <= x)
    a, b = a[take], b[take]
    if not len(a):
        return 0.0
    return float(
        np.ptp(a[:, 1] + (b[:, 1] - a[:, 1]) * (x - a[:, 0]) / (b[:, 0] - a[:, 0]))
    )


def waviness(points):
    # Extra change of heading within the two shanks. A monotone
    # turn costs zero. The intentional corners of the tip are excluded.
    regions = []
    for seq in [points, points[::-1]]:
        end = int(np.argmax(seq[:, 0] > points[:, 0].max() - 39))
        if end < 4:
            continue
        sub = sample_line(seq[:end], 16)
        v = np.diff(sub, axis=0)
        a = np.diff(np.unwrap(np.arctan2(v[:, 1], v[:, 0])))
        regions.append(float(np.rad2deg(np.sum(np.abs(a)) - abs(np.sum(a)))))
    return float(np.mean(regions)) if regions else 0.0


def compare(arc, depth, turns, truth, k):
    ref, d, expected, n = truth
    through = min(depth, d)
    p = crop(arc, depth - through)
    q = crop(ref.astype(float), d - through)
    a, b = sample_line(p, 97), sample_line(q, 97)
    mae = float(np.linalg.norm(a - b, axis=1).mean())
    corner = float(len(turns) == n and turns == expected)
    area = abs(float(ink(p) - ink(q)))
    # Distinct from raw arc error. How far are outline samples from
    # *any* point of the other curve, averaged in both directions?
    u = a[:, 0, None] - b[None, :, 0]
    v = a[:, 1, None] - b[None, :, 1]
    delta = u * u + v * v
    chamfer = float((np.sqrt(delta.min(0)).mean() + np.sqrt(delta.min(1)).mean()) * 0.5)
    return [
        mae,
        corner,
        abs(detail(k, p) - detail(k, q)),
        area,
        chamfer,
        waviness(a) if k in (1, 2) else 0.0,
        waviness(b) if k in (1, 2) else 0.0,
    ]


def row(line):
    c, seq = json.loads(line)
    if LABELS.get(c, 5) not in GROUPS:
        return []
    scores = []
    for w, layers, cuts in seq:
        for i, k, x, designs in cuts:

            @lru_cache(6)
            def inspect(path, k=k, x=x):
                return printed(path, k, x)

            for label in range(len(designs) // 2):
                key = (c, w, i, k, label)
                if key not in TARGETS:
                    continue
                truth = TARGETS[key]
                ctrl, new = designs[label * 2 : label * 2 + 2]
                proposed = new[-1] or layers[i]
                paths = [
                    layers[i],
                    ctrl[1] if ctrl[2] == "Changed" else layers[i],
                    new[1] if new[2] == "Changed" else layers[i],
                    proposed,
                ]
                try:
                    result = []
                    for path in paths:
                        arc, turns = inspect(path)
                        result.append(compare(arc, x[3], turns, truth, k))
                except Exception as e:
                    raise ValueError((key, path[:50], str(e))) from e
                scores.append([*key, ctrl[2], new[2], result])
    return scores


def test(file, split, jobs):
    global TARGETS, GROUPS
    GROUPS = {"dev": {1}, "test": {2}, "extra": {5}}[split]
    TARGETS = targets(split == "extra", GROUPS)
    dest = HOME / (split + "-scores.jsonl")
    count = 0
    # Share only immutable target arrays with the Linux worker processes.
    import multiprocessing as mp

    with (
        file.open() as src,
        mp.get_context("fork").Pool(jobs) as workers,
        dest.open("w") as out,
    ):
        for i, batch in enumerate(workers.imap(row, src, chunksize=9)):
            for r in batch:
                out.write(
                    json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n"
                )
                count += 1
            if i % 250 == 0:
                print(split, i, count, flush=True)
    print(split, count, len(TARGETS))
    assert count == len(TARGETS)


def summary(split):
    records = [json.loads(row) for row in (HOME / (split + "-scores.jsonl")).open()]
    for st in range(2):
        for w in [0] if st == 1 else [0, -1, 1]:
            for k in range(4):
                rows = [a for a in records if a[4] == st and a[1] == w and a[3] == k]
                x = np.stack([r[-1] for r in rows])
                print(
                    st,
                    w,
                    k,
                    len(rows),
                    int(np.mean([r[-2] == "Changed" for r in rows]) * 100),
                    "d",
                    x[:, :, 0].mean(0).round(2),
                    "corn",
                    (100 * x[:, :, 1].mean(0)).round(1),
                    "feature",
                    x[:, :, 2].mean(0).round(2),
                )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("split", choices=["dev", "test", "extra"])
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--file")
    o = p.parse_args()
    if o.file:
        test(HOME / o.file, o.split, o.jobs)
    summary(o.split)
