"""Measure corners in emitted vector geometry, independently of its heatmap."""

from argparse import ArgumentParser
from pathlib import Path
import json
from time import monotonic

import numpy as np

from tip_arcs import bez
from tip_ffi import Runtime, cubics
from tip_harvest import open_data, FAMILIES
from tip_priors import ANGLE, edge_set, signature
from tip_compare import Cast
from tip_matrix import format_query, scaffold, BAND
from tip_reference import table
from tip_set import context
from sources import ROOT, hash_of
from traces import sample_line

FLAT = bez(np.linspace(0.0, 1.0, 25))
LIMIT = 2.5
PROPERTIES = (
    "valid",
    "segments",
    "lines",
    "true",
    "poly_n",
    "poly_ok",
    "broad_n",
    "broad_ok",
    "neural_n",
    "neural_ok",
    "cff_n",
    "cff_ok",
    "raw_error",
    "cff_error",
    "shift",
    "join_deg",
    "straight_count",
    "window_width",
)


def compare(x, y):
    # Maximum cardinality matching on a line with fixed tolerance. Sort
    # exact junctions in arc order, each endpoint can be used only once.
    i = j = n = 0
    while i < len(x) and j < len(y):
        if x[i] < y[j] - LIMIT:
            i += 1
        elif y[j] < x[i] - LIMIT:
            j += 1
        else:
            i += 1
            j += 1
            n += 1
    return n


def changes(left, right):
    a = left[..., 0] * right[..., 1] - left[..., 1] * right[..., 0]
    b = (left * right).sum(-1)
    return abs(np.arctan2(a, b))


def ideas(y):
    edge = np.diff(y, axis=1)
    poly = changes(edge[:, :-1], edge[:, 1:])
    # A strong broad-curvature alternative: turns over two steps,
    # greedy non-maximum suppression within two sample positions.
    turn = changes(y[:, 2:-2] - y[:, :-4], y[:, 4:] - y[:, 2:-2])
    turn = np.pad(turn, ((0, 0), (2, 2)))
    keep = np.ones_like(turn, bool)
    for j in [1, 2]:
        keep &= (turn >= np.roll(turn, j, axis=1)) & (turn > np.roll(turn, -j, axis=1))
    return poly >= ANGLE, keep & (turn >= 0.73)


def actual(p, feat):
    cub, lines = cubics(p)
    dense = FLAT @ cub
    spans = np.linalg.norm(np.diff(dense, axis=1), axis=2).sum(1)
    d = np.cumsum(spans)
    angles = changes(cub[:-1, 3] - cub[:-1, 2], cub[1:, 1] - cub[1:, 0])
    times = (96.0 * d[:-1] / d[-1])[angles >= ANGLE]
    v = np.stack([cub[0, 1] - cub[0, 0], cub[-1, 2] - cub[-1, 3]])
    tangents = changes(v, feat[4:].reshape(2, 2))
    error = np.degrees(tangents.max())
    return sample_line(dense.reshape(-1, 2), 97), times, lines, error


def emit(program, bank, query, pixels, hints, dicts):
    k, f = query
    m, basis, scale = dicts
    h, x, labels = bank
    refs = format_query(x, h)
    from tip_matrix import encode

    codes = (encode(labels, x) - m) @ basis.T / scale
    program.set_examples(refs, codes)
    q = format_query(f, k)
    z = np.concatenate(
        [program.draw(q[i : i + 128], pixels[i : i + 128]) for i in range(0, len(q), 128)]
    )
    y = ((z * scale) @ basis + m).reshape(-1, 97, 2) * BAND + scaffold(f[:, 3], f[:, 2])
    return y, program.finish(y, f, k, hints)


def analyze(root, face, runtime, tables, engine, rows):
    label = rows[:, 5]
    d, _ = open_data(root, face)
    name = FAMILIES[face]
    data = np.load(root / "nibs/edges" / (name + ".npz"))
    idx = data["idx"]
    joints = data["joint"]
    straight = data["straight"]
    ref = d["row"][:, 1] == 4
    refk = d["row"][ref, 2]
    bank = (refk, d["feat"][ref], d["target"][ref])
    hints = signature(refk, edge_set(root, name)[ref])
    f = engine.feat[rows[:, 4]]
    samples = engine.photo[rows[:, 4]]
    ehat, e = emit(runtime, bank, (rows[:, 3], f), samples, hints, tables)
    target = d["target"][label]
    before = engine.original[rows[:, 4]]
    end = before.copy()
    checks = []
    for i, (ok, n, guesses, p) in enumerate(e):
        if ok:
            end[i], _, _, join = actual(p, f[i])
        else:
            join = 0.0
        checks.append((ok, n, join))
    h = np.flatnonzero(d["row"][:, 1] == 2)
    tags = d["row"][h]
    outcomes = []
    features = d["feat"][h]
    ink = context(d["ink"][h]).astype(np.float32) / 128.0 - 0.32
    y, final = emit(runtime, bank, (tags[:, 2], features), ink, hints, tables)
    poly, wide = ideas(y)
    for i, (ok, n, knots, program) in enumerate(final):
        row = h[i]
        exact = joints[idx[row] : idx[row + 1]]
        truth = exact[abs(exact[:, -1]) >= ANGLE, 0]
        approx, sharp, lines, join = actual(program, features[i])
        raw = y[i]
        goal = d["target"][row]

        def L(x):
            return float(np.linalg.norm(x, axis=1).mean())

        sides = []
        for cuts in [np.flatnonzero(poly[i]) + 1, np.flatnonzero(wide[i]), knots[:, 0], sharp]:
            sides.extend([len(cuts), compare(truth, cuts)])
        outcomes.append(
            [
                ok,
                n,
                lines.sum(),
                len(truth),
                *sides,
                L(raw - goal),
                L(approx - goal),
                L(approx - raw),
                join,
                straight[row].sum(),
                features[i, 3],
            ]
        )

    def error(t):
        return np.linalg.norm(t - target, axis=2).mean(1)

    return (
        np.column_stack((np.full(len(tags), face), tags[:, 0], tags[:, 2])),
        np.asarray(outcomes),
        np.column_stack([checks, error(ehat), error(end), error(before)]),
    )


def run(root, folder):
    t = monotonic()
    base = root / "nibs"
    dest = base / folder
    runtime = Runtime(root)
    tables = table(root)
    engine = Cast(root)
    with np.load(dest / "engine2.npz") as f:
        labels = f["labels"]
        reference = f["echo-long"][:, 0]
    result = []
    for i, face in enumerate(FAMILIES):
        tags, stats, kage = analyze(root, i, runtime, tables, engine, labels[labels[:, 0] == i])
        result.append((tags, stats, kage))
        print(
            face,
            len(stats),
            np.round(stats[:, [0, 1, 3, 10, 12, 13]].mean(0), 3),
            round(monotonic() - t, 1),
            flush=True,
        )
    tags, stats, kage = map(np.concatenate, zip(*result))
    print("max difference", round(float(abs(kage[:, 3] - reference).max()), 5))
    print("valid", kage[:, 0].mean(), stats[:, 0].mean())
    output = dest / "corners.npz"
    np.savez(output, tags=tags, stats=stats, engine=kage, labels=labels)
    distilled = {
        "properties": PROPERTIES,
        "engine": ["valid", "segments", "join_deg", "quant", "final", "base"],
        "stats": hash_of(output),
        "weights": hash_of(base / "finish/model.safetensors"),
    }
    output.with_suffix(".json").write_text(json.dumps(distilled, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", default="held")
    a = p.parse_args()
    run(a.root, a.out)
