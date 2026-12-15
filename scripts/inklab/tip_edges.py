"""Recover actual interruptions of tangent, line runs and native joins.

A point inside a continuous cubic is not considered a corner. Subsampling
an arc onto an equally spaced polyline by itself loses the position of
sharp transitions. Keep extra supervision for these features.
"""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic
import json
import numpy as np

from sources import ROOT, fonts, hash_of
from tip_harvest import FAMILIES
from tip_arcs import curves, FRAME, SAMPLES
from elastic_curves import Contours


def direction(ctrl, sign):
    if sign < 0:
        ctrl = ctrl[::-1]
    for v in ctrl[1:] - ctrl[0]:
        d = np.linalg.norm(v)
        if d > 1.0e-5:
            return sign * v / d
    return np.zeros(2)


def corners(ring, start, end, frame):
    data = []
    for i in np.arange(int(np.floor(start)) + 1, int(np.ceil(end))):
        j = int(i) % len(ring.lines)
        incoming = direction(ring.controls[j - 1], -1)
        if not incoming.any():
            continue
        outgoing = direction(ring.controls[j], 1)
        # Bridge collapsed spans only once. A signed zero in atan2
        # would otherwise look like a spurious 180-degree turn.
        step = int(i) + 1
        while not outgoing.any() and step < end:
            outgoing = direction(ring.controls[step % len(ring.lines)], 1)
            step += 1
        if not outgoing.any():
            continue
        x, y = incoming @ frame
        u, v = outgoing @ frame
        turn = np.arctan2(x * v - y * u, x * u + y * v)
        data.append([float(i), x, y, u, v, turn])
    return data


def features(ring, kind, cut, feat, goal):
    start, end = cut[:2]
    n = len(ring.lines)
    if end <= start:
        end += n
    t = ring.time[:-1]
    times = np.where(t <= start, t + n, t)
    ids = np.flatnonzero(times < end)
    ids = ids[np.argsort(times[ids])]
    m = np.r_[start, times[ids], end]
    xy = np.vstack([ring.at(start), ring.points[ids], ring.at(end)])
    frame = FRAME[kind]
    p = (xy - feat[:2]) @ frame
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    dist = s * (SAMPLES - 1) / s[-1]
    columns = np.arange(SAMPLES)
    x = np.stack([np.interp(columns, dist, coord) for coord in p.T], 1)
    if abs(x - goal).max() > 0.01:
        raise ValueError(("incorrect alignment", float(abs(x - goal).max())))
    # Line category at each interval midpoint.
    seg = np.searchsorted(dist, columns[:-1] + 0.5, side="right") - 1
    is_line = ring.lines[np.floor(m[seg]).astype(int) % n]
    knots = []
    for when, ax, ay, bx, by, turn in corners(ring, start, end, frame):
        j = np.searchsorted(m, when)
        if abs(m[j] - when) > 1.0e-6:
            raise ValueError("missing native knot")
        knots.append([dist[j], *p[j], ax, ay, bx, by, turn])
    return is_line, knots


def annotate(root, family):
    from tip_dev import DEV

    t = monotonic()
    folder = root / "nibs"
    dst = folder / "edges"
    dst.mkdir(exist_ok=True)
    sub = "dev" if family in DEV else "data"
    file = folder / sub / (family + ".npz")
    with np.load(file) as data:
        labels = data["row"]
        cut = data["cut"]
        feat = data["feat"]
        goal = data["target"]
    face = Contours(fonts(root)[family])
    last = None
    lines = []
    index = [0]
    joints = []
    try:
        for row, span, q, y in zip(labels, cut, feat, goal, strict=True):
            cp, split, k, stroke, r, total = row
            if cp != last:
                ink = curves(face.get(chr(cp)))
                last = cp
            mask, knots = features(ink[r], k, span, q, y)
            lines.append(mask)
            joints.extend(knots)
            index.append(len(joints))
    finally:
        face.close()
    item = dst / (family + ".npz")
    joint = np.asarray(joints, np.float32)
    np.savez(item, idx=np.asarray(index, np.int32), joint=joint, straight=np.stack(lines))
    info = dict(family=family, input=hash_of(file), sha=hash_of(item))
    item.with_suffix(".json").write_text(json.dumps(info) + "\n")
    print(
        family,
        len(goal),
        len(joint),
        int((abs(joint[:, -1]) > 0.4).sum()),
        round(monotonic() - t, 1),
        flush=True,
    )


if __name__ == "__main__":
    from tip_dev import DEV

    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--faces", nargs="+", default=FAMILIES + DEV)
    a = p.parse_args()
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        tasks = [pool.submit(annotate, a.root, f) for f in a.faces]
        for task in tasks:
            task.result()
