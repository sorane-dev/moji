"""A post hoc safeguard for reference sets with zero observed corners.

This is a separate development check. It does not replace the held-out
scores or the already fixed conditions of the blind deck.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np

from sources import ROOT
from tip_dev import DEV
from tip_edges import annotate
from tip_harvest import atomic
from tip_priors import signature, edge_set, ANGLE
from tip_corner_score import actual, emit, compare
from tip_ffi import Runtime
from tip_reference import table
from tip_set import context


def run_one(root, runtime, name, split):
    if name not in DEV and split == 1:
        if not (root / "nibs/dev" / (name + ".npz")).exists():
            atomic(root, 0, 0, name)
        DEV.append(name)
        if not (root / "nibs/edges" / (name + ".npz")).exists():
            annotate(root, name)
    file = root / "nibs" / ("dev" if split == 1 else "data") / (name + ".npz")
    with np.load(file) as d:
        a = d["row"]
        ref = a[:, 1] == 4
        m = a[:, 1] == split
        y = d["target"][m]
        f = d["feat"][m]
        bank = (a[ref, 2], d["feat"][ref], d["target"][ref])
        obs = context(d["ink"][m]).astype(np.float32) / 128.0 - 0.32
    v = edge_set(root, name)
    hdr = signature(bank[0], v[ref])
    assert hdr[:, :, 3].max() == 0
    roles = a[m, 2]
    pred, r1 = emit(runtime, bank, (roles, f), obs, hdr, table(root))
    r2 = runtime.finish(pred, f, roles, hdr, 1.01)
    with np.load(root / "nibs/edges" / (name + ".npz")) as d:
        idx = d["idx"]
        marks = d["joint"]

    def collect(result):
        truth = tp = proposal = valid = 0
        diff = []
        for j, row in enumerate(np.flatnonzero(m)):
            ok, _, _, p = result[j]
            points, c, _, _ = actual(p, f[j])
            expected = marks[idx[row] : idx[row + 1]]
            expected = expected[abs(expected[:, -1]) >= ANGLE, 0]
            valid += ok
            truth += len(expected)
            proposal += len(c)
            tp += compare(expected, c)
            diff.append(np.linalg.norm(points - y[j], axis=-1).mean())
        return {
            "n": len(diff),
            "valid": valid,
            "error": float(np.mean(diff)),
            "true": truth,
            "matched": tp,
            "extra": proposal - tp,
            "lost": truth - tp,
        }

    return dict(before=collect(r1), smooth=collect(r2), split=split)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/nibs-smooth.json"))
    a = p.parse_args()
    rows = {}
    runtime = Runtime(a.root)
    for f in [
        "HinaMincho-Regular",
        "ZenAntiqueSoft-Regular",
        "ZenMaruGothic-Regular",
        "KiwiMaru-Regular",
    ]:
        rows[f] = run_one(a.root, runtime, f, 2 if f == "HinaMincho-Regular" else 1)
        print(f, rows[f], flush=True)
    a.out.write_text(json.dumps(rows, indent=1) + "\n")
