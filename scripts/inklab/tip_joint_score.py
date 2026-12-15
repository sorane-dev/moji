"""Read discontinuities from actual closed-form contour programs.

Use the signed turn threshold of the original corner study. Exclude the
two points where the new arc is spliced into the body. A sequence match
means only number, order and direction, not placement, smoothness or
likeness. A second test measures location on the original arc-length scale.
"""

from argparse import ArgumentParser
from collections import Counter
import json
from math import atan2
from pathlib import Path

import numpy as np
from sources import ROOT, hash_of
from tip_audit import decode
from tip_priors import ANGLE
from tip_press_audit import rows
from tip_wide import FONTS

TOLERANCE = 2.5


def signature(points):
    return "".join("+" if t > 0 else "-" for _, t in points)


def events(path):
    """Tangent from the first nonzero handle. Sample cubics for length only."""
    x, y = path[:2]
    i = 2
    prev = None
    distance = 0.0
    out = []
    while i < len(path):
        n = path[i]
        if n == 1:
            a, b = path[i + 1 : i + 3]
            dx, dy = ux, uy = a - x, b - y
            length = (dx * dx + dy * dy) ** 0.5
        else:
            assert n == 3
            lx, ly, rx, ry, a, b = path[i + 1 : i + 7]
            dx, dy = lx - x, ly - y
            if dx * dx + dy * dy < 1.0e-10:
                dx, dy = rx - x, ry - y
            if dx * dx + dy * dy < 1.0e-10:
                dx, dy = a - x, b - y
            ux, uy = a - rx, b - ry
            if ux * ux + uy * uy < 1.0e-10:
                ux, uy = a - lx, b - ly
            if ux * ux + uy * uy < 1.0e-10:
                ux, uy = a - x, b - y
            px, py, length = x, y, 0.0
            for j in range(1, 25):
                t = j / 24
                r = 1 - t
                q0, q1, q2, q3 = r * r * r, 3 * r * r * t, 3 * r * t * t, t * t * t
                gx, gy = x * q0 + lx * q1 + rx * q2 + a * q3, y * q0 + ly * q1 + ry * q2 + b * q3
                length += ((gx - px) ** 2 + (gy - py) ** 2) ** 0.5
                px, py = gx, gy
        if length > 1.0e-5:
            if prev is not None:
                u, v = prev
                angle = atan2(u * dy - v * dx, u * dx + v * dy)
                if abs(angle) >= ANGLE:
                    out.append((distance, angle))
            distance += length
            prev = (ux, uy)
        x, y = a, b
        i += 2 * n + 1
    assert len(path) == i and distance > 0
    return [(s * 96 / distance, a) for s, a in out]


def compare(a, b):
    # One-to-one increasing matches with like sign. Count the longest
    # chain of positions within the shared 2.5 interval tolerance.
    prev = [0] * (len(b) + 1)
    for t, u in a:
        cur = [0]
        for j, (s, v) in enumerate(b):
            ok = u * v > 0 and abs(t - s) <= TOLERANCE
            cur.append(max(prev[j + 1], cur[-1], prev[j] + int(ok)))
        prev = cur
    return prev[-1]


def inventory(target, drawn):
    n = len(target)
    ref = [signature(t) for t in target]
    seq = [signature(a) for a in drawn]
    exact = sum(r == k for r, k in zip(ref, seq, strict=True))
    hits = sum(compare(a, b) for a, b in zip(target, drawn, strict=True))
    left = sum(map(len, target))
    right = sum(map(len, drawn))
    return {
        "n": n,
        "sequence": exact,
        "sequenceRate": round(exact / n, 6),
        "target": left,
        "drawn": right,
        "correct": hits,
        "F1": round(2 * hits / (left + right), 6) if left + right else 1.0,
        "common": Counter(seq).most_common(4),
    }


def read_trial(root, name, dest, tags):
    ids = {(cp, s, k): i for i, (cp, _, k, s, *_) in enumerate(tags)}
    series = [None] * len(tags)
    for c, (parts, marks), decisions, _ in rows(root / "nibs/press" / dest, name):
        for (layer, k, alt, reason), mark in zip(decisions, marks, strict=True):
            assert mark[:2] == [layer, k]
            stroke = parts[layer][0]
            j = ids.get((ord(c), stroke, k))
            if j is not None:
                assert series[j] is None
                series[j] = events(alt or decode(parts[layer][2]))
    assert all(x is not None for x in series)
    return series


def face(root, name, methods):
    folder = root / "nibs/edge"
    record = json.loads((folder / "angles" / (name + ".json")).read_text())
    prior = json.loads((root / "nibs/wide" / (name + ".json")).read_text())
    loc = folder / "angles" / (name + ".turns.json")
    assert record["turns"] == hash_of(loc) and record["archive"] == prior["archive"]
    with np.load(folder / (name + ".npz")) as f:
        tags = f["tags"]
    raw = json.loads(loc.read_text())
    refs = [raw[i] for i in tags[:, 5]]
    ys = {d: read_trial(root, name, d, tags) for d in methods}
    out = []
    for k in range(4):
        take = np.flatnonzero(tags[:, 2] == k)
        expected = [refs[i] for i in take]
        stage = {"reference": Counter(signature(p) for p in expected).most_common(4)}
        for key, trial in ys.items():
            stage[key] = inventory(expected, [trial[i] for i in take])
        print(
            name,
            k,
            stage["reference"][0],
            *[(v, stage[v]["sequenceRate"], stage[v]["F1"]) for v in methods],
            flush=True,
        )
        out.append(stage)
    return out


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--methods", nargs="+", default=["column", "rim"])
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    log = {n: face(a.root, n, a.methods) for n, _ in FONTS[:4]}
    if a.out:
        a.out.write_text(
            json.dumps(
                {"angle": ANGLE, "window": TOLERANCE, "faces": log}, allow_nan=False, indent=1
            )
            + "\n"
        )
