"""Separate a mismatch already present in the donor from a newly created one."""

import argparse
import json
from pathlib import Path

import numpy as np

from kana_data import QUERY, files, PANEL
from metrics import topology
from print_data import Face
from shape_guard import counts
from sources import ROOT


def compare(a, b, goal=None):
    different = (a != b).any(-1)

    def flag(x):
        return int(x.sum())

    out = dict(
        n=len(a),
        different=flag(different),
        lost=flag(a[:, 1] < b[:, 1]),
        gained=flag(a[:, 1] > b[:, 1]),
        split=flag(a[:, 0] > b[:, 0]),
        joined=flag(a[:, 0] < b[:, 0]),
    )
    if goal is not None:
        was = (b != goal).any(-1)
        now = (a != goal).any(-1)
        out.update(
            old_error=flag(was),
            now_error=flag(now),
            made_wrong=flag(now & ~was),
            fixed=flag(was & ~now),
            both_wrong=flag(was & now),
        )
    return out


def run(root, split):
    folder = root / f"elastic-{split}"
    spec = json.loads((folder / "summary.json").read_text())
    sizes = [32, 64, 96, 128, 192, 256, 384]
    metrics = ["vector", "substantial", *map(str, sizes)]
    keys = [k for k in ["base", "local", "safe", "guard", "stable"] if k in spec["methods"]]
    counts_by = {k: {m: [] for m in metrics} for k in keys}
    goal = []
    labels = []
    for i, face in enumerate(PANEL[split]):
        truth = Face(files(root)[face])
        goal.extend([topology(truth.draw(c) >= 128) for c in QUERY])
        labels.extend([face + " " + c for c in QUERY])
        for k in keys:
            x = counts(root / spec["paths"][k][i], QUERY, sizes)
            for m in metrics:
                counts_by[k][m].append(x[m])
        print(i, face, flush=True)
    X = {key: {m: np.vstack(values) for m, values in row.items()} for key, row in counts_by.items()}
    report = {}
    table = {"target_128": np.stack(goal), "labels": labels}
    for k in keys:
        summary = {}
        for m in metrics:
            b = X["base"][m]
            a = X[k][m]
            table[k + "_" + m] = a
            summary[m] = compare(a, b, np.stack(goal) if m == "128" else None)
        print(
            k,
            [f"{m}=" + str(z["different"]) for m, z in summary.items()],
            summary["128"],
            flush=True,
        )
        report[k] = summary
    np.savez_compressed(folder / "structures.npz", **table)
    (folder / "structures.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["test", "val", "final", "extra"], default="test")
    run(**vars(p.parse_args()))
