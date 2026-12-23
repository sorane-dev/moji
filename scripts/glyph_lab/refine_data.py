"""Separate auxiliary strokes for learning how to interpret a predicted mask.

For each outer test split the original detector sees training identities, the
pixel calibrator sees validation identities, and neither sees test identities.
Within calibration keep the first deletion and the original together for
checking hyperparameters. Repeated near-duplicates share their split too.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from ink_audit import PHASES, forecasts
from ink_locator import load, params
from metrics import save_json
from omission_data import FOLDS, indices, open_data
from prepare import digest

INNER = 3
SEED = 129007
KEY = "refine"


def split(doc, fold):
    """Return validation, inner groups, auxiliary pairs and test positions."""
    train, val, test = indices(doc, fold)
    eligible = np.asarray(doc["eligible"], bool)
    near = np.arange(len(doc["fold"]))
    for g in doc["merged"]:
        near[g] = min(g)
    # A merged class can have members excluded due to clipped output.
    reps = near[val]
    rng = np.random.default_rng(SEED + fold)
    bins = {}
    for j, g in enumerate(rng.permutation(np.unique(reps))):
        bins[g] = j % INNER
    assignment = np.array([bins[g] for g in reps])
    slots = np.stack(np.nonzero(eligible[1:, val]), 1)
    slots[:, 0] += 1
    if (
        np.unique(assignment).size != INNER
        or np.intersect1d(reps, near[test]).size
        or np.intersect1d(reps, near[train[:, 1]]).size
    ):
        raise ValueError("overlapping auxiliary split")
    return val, assignment, slots, test


def source(root, fold):
    return {
        "base": digest(root / "omission/data.json"),
        "estimator": digest(params(root, fold).with_suffix(".json")),
        "phases": [list(v) for v in PHASES],
        "inner": INNER,
        "seed": SEED,
        "outer": fold,
    }


def aux(root, fold):
    return root / KEY / f"aux-{fold}.npz"


def observations(data, masks, pairs, val):
    variant, pos = pairs.T
    index = val[pos]
    return (
        masks["changed"][variant, index],
        data["ref"][index],
        masks["aligned"][variant, index],
    )


def restore(root, fold, pairs):
    path = aux(root, fold)
    meta = read(path.with_suffix(".json"))
    if meta != {"config": source(root, fold), "arrays": digest(path)}:
        raise ValueError("stale auxiliary forecasts")
    with np.load(path, allow_pickle=False) as item:
        if not np.array_equal(pairs, item["pairs"]):
            raise ValueError("different auxiliary identities")
        return {k: item[k] for k in ("canonical", "shifted", "heat")}


def generate(root, fold):
    path = aux(root, fold)
    path.parent.mkdir(exist_ok=True, parents=True)
    _, data, masks, doc = open_data(root)
    val, groups, pairs, _ = split(doc, fold)
    if path.with_suffix(".json").exists():
        restore(root, fold, pairs)
        return
    started = monotonic()
    net, _ = load(root, fold)
    outputs = []
    for offset in range(0, len(pairs), 256):
        batch = pairs[offset : offset + 256]
        heat, pred = forecasts(net, observations(data, masks, batch, val))
        outputs.append({**pred, "heat": heat["shifted"]})
        print(
            fold,
            len(val),
            np.bincount(groups),
            offset + len(batch),
            len(pairs),
            round(monotonic() - started, 1),
            flush=True,
        )
    np.savez_compressed(
        path,
        pairs=pairs,
        **{k: np.concatenate([a[k] for a in outputs]) for k in outputs[0]},
    )
    save_json(
        path.with_suffix(".json"),
        {"config": source(root, fold), "arrays": digest(path)},
    )
    restore(root, fold, pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("fold", nargs="+", type=int, choices=range(FOLDS))
    args = parser.parse_args()
    torch.set_num_threads(1)
    for k in args.fold:
        generate(args.root, k)
