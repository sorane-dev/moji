"""Test predictions of observable design choices, before image synthesis."""

import argparse
import json
from pathlib import Path
import numpy as np
import torch

from archive import ROOT
from column_bank import load
from column_plan import NAMES, platform, strip, score
from columns import rows
from metrics import interval


def report(scores, pg):
    score = scores.sum(1)
    ids, index = np.unique(pg, return_inverse=True)
    grouped = np.bincount(index.ravel(), weights=score) / np.bincount(index.ravel())
    return dict(
        bits_per_tile=float(score.mean()),
        per_page=float(grouped.mean()),
        ci_pages=interval(grouped),
        n=len(pg),
        pages=len(ids),
        terms=dict(zip(NAMES, tuple(map(float, scores.mean(0))))),
    )


def trials(data, n, exclude=None):
    idx = rows(data, n, True)
    if exclude is None:
        return idx
    avoid = rows(exclude, n, True)
    seq = {tuple(row) for row in exclude["y"][avoid[:, None] + np.arange(n)]}
    y = data["y"][idx[:, None] + np.arange(n)]
    return idx[[tuple(row) not in seq for row in y]]


@torch.inference_mode()
def safeguards(net, data):
    y, b, tags = strip(data, rows(data, 4)[:20], 4, True)
    ref = net(y, b, tags)
    for j in range(4):
        for k in range(4):
            modified = tags.clone()
            modified[:, j, k:] = 0
            modified[:, j + 1 :] = 0
            alt = net(y, b, modified)
            for m, (p, q) in enumerate(zip(ref, alt)):
                upto = j + int(m <= k)
                assert torch.equal(p[:, :upto], q[:, :upto]), (j, k, m)
    seed = np.arange(len(y))
    a = net.choose(y, b, seed)
    b2 = net.choose(y[:1], b[:1], seed[:1])
    assert np.array_equal(a[:1], b2)
    assert (a[:, -1, 0] == -1).all()
    print("teacher-forcing causality and seed check passed", flush=True)


@torch.inference_mode()
def run(root):
    net = platform(root)
    val = load(root, "val")
    test = load(root, "test")
    safeguards(net, val)
    output = root / "column-plan"
    result = {}
    for split, data in [("val", val), ("test", test)]:
        result[split] = {}
        for n in (3, 4, 6, 8):
            idx = trials(data, n, val if split == "test" else None)
            pg = data["id"][idx, 0]
            scores = {}
            for mode in ["independent", "local", "context"]:
                chunks = [
                    score(net, strip(data, p, n, True), mode).mean(1).numpy()
                    for p in np.array_split(idx, 1 + len(idx) // 64)
                ]
                scores[mode] = np.concatenate(chunks)
            scores["gain"] = scores["independent"] - scores["context"]
            scores["history_gain"] = scores["local"] - scores["context"]
            entry = {k: report(q, pg) for k, q in scores.items()}
            entry["works"] = len(np.unique(data["b"][idx]))
            entry["strings"] = len(np.unique(data["y"][idx[:, None] + np.arange(n)], axis=0))
            result[split][n] = entry
            print(
                split,
                n,
                len(idx),
                *(round(entry[k]["bits_per_tile"], 4) for k in scores),
                entry["gain"]["ci_pages"],
                flush=True,
            )
    (output / "assessment.json").write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))
