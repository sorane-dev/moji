"""Measure susceptibility of endpoint inference to misplaced strokes.

A rigid translation of a single stroke preserves its original label as a
counterfactual. Some perturbed labels cease to be visually appropriate. These
are tests of stability only. Endpoint placement is never inferred from a
test-set answer and the training variant is generated on MJ alone.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from metrics import save_json
from peer_study import KEY, fingerprint, split
from prepare import digest
from scale_data import teach
from terminal_data import MIN_DELTA, SCALES, dataset, kind, render, source
from terminal_eval import (
    RATE,
    by_type,
    estimators,
    evidence,
    features,
    predict,
    zones,
)
from terminal_gpu import cached

LEVELS = (1.0, 3.0, 6.0)
SEED = 879918
BATCH = 144


def offsets(program, idx, dx, dy):
    pieces = program.split("$")
    t = pieces[idx].split(":")
    if kind(pieces[idx]) is None or not np.isfinite([dx, dy]).all():
        raise ValueError("invalid endpoint intervention")
    for j in range(3, len(t)):
        x = float(t[j]) + (dx if j % 2 else dy)
        t[j] = f"{x:.2f}".rstrip("0").rstrip(".")
    pieces[idx] = ":".join(t)
    return "$".join(pieces)


def trials(rows, ok, part):
    # Select at most one visible example per endpoint type in each master.
    # Sampling is independent of the label and of estimator confidence.
    use = np.flatnonzero(zones(rows, ok))
    rng = np.random.default_rng(SEED + 1)
    shuffled = rng.permutation(use)
    _, ids = np.unique(rows[shuffled][:, [0, 2]], axis=0, return_index=True)
    keys = np.sort(shuffled[ids])
    if part == "train":
        keys = keys[rows[keys, 0] < 22000]
    return keys


def settings(root, part):
    return {
        "version": 1,
        "seed": SEED,
        "cases": digest(root / f"terminals/{part}/data.json"),
        "source": fingerprint(root),
        "levels": list(LEVELS),
        "part": part,
    }


def prepare(root, part):
    start = monotonic()
    rng = np.random.default_rng(SEED)
    allrows, programs, deps, font = source(root, part)
    _, meta, valid, _ = dataset(root, part)
    selected = trials(meta, valid, part)
    views = meta[selected]
    # Each level uses the same direction. Limit extreme offsets to two sigmas.
    noise = rng.standard_normal((len(selected), 2)).clip(-2, 2)
    dest = root / "terminals" / part / "jitter.npz"
    if dest.exists():
        raise FileExistsError(dest)
    predicted = []
    eligible = []
    for k, sigma in enumerate(LEVELS):
        current = []
        active = []
        for lo in range(0, len(selected), BATCH):
            sl = slice(lo, lo + BATCH)
            info = views[sl].copy()
            options = []
            for j, (item, shift) in enumerate(zip(info, noise[sl], strict=True)):
                i, m = int(item[0]), int(item[1])
                step = np.round(shift * sigma, 2)
                revised = offsets(programs[i], m, *step)
                after = kind(revised.split("$")[m])
                if after is None or tuple(after[:2]) != tuple(item[2:4]):
                    raise ValueError("translation changed endpoint label")
                item[0] = j
                item[4:6] += step
                options.append(revised)
            guide = Master(font, [allrows[int(i)] for i in views[sl, 0]])
            guides = {s: teach(guide, s) for s in SCALES}
            ink, ok, area = render(options, deps, guides, info)
            active.append(ok & (area >= MIN_DELTA))
            current.append(features(ink)[0])
        predicted.append(np.concatenate(current))
        eligible.append(np.concatenate(active))
        print(
            part,
            k,
            len(selected),
            int(eligible[-1].sum()),
            round(monotonic() - start, 1),
            flush=True,
        )
    np.savez_compressed(
        dest, positions=selected, x=np.stack(predicted), valid=np.stack(eligible)
    )
    save_json(
        dest.with_suffix(".json"), {"spec": settings(root, part), "data": digest(dest)}
    )


def cases(root, part, rows, keep):
    p = root / "terminals" / part / "jitter.npz"
    config = read(p.with_suffix(".json"))
    if config["data"] != digest(p) or config["spec"] != settings(root, part):
        raise ValueError("changed translation challenge")
    with np.load(p, allow_pickle=False) as source_data:
        idx = source_data["positions"]
        if not np.array_equal(idx, trials(rows, keep, part)):
            raise ValueError("inconsistent jitter subset")
        return idx, source_data["x"], source_data["valid"]


def train(root):
    x, _, rows, keep = evidence(root, "train")
    idx, visible, ok = cases(root, "train", rows, keep)
    baseline = estimators(x, rows, keep)
    augmented = estimators(
        np.concatenate([x, *visible]),
        np.concatenate([rows] + [rows[idx]] * len(LEVELS)),
        np.concatenate([keep, *ok]),
    )
    return {"trees": baseline, "augmented": augmented}


def summary(values):
    return [
        (
            k,
            round(v["auc"], 4),
            [
                (r["recovered"], r["swapped"], r["false"], r["intact"])
                for r in v["operating"][str(RATE)].values()
            ],
        )
        for k, v in values.items()
    ]


def report(root):
    models = train(root)
    x, _, info, valid = evidence(root, KEY)
    idx, changed, ok = cases(root, KEY, info, valid)
    _, parts = split(root)
    gx, _, gi, gv = evidence(root, "gj")
    matched = ok.all(0)
    if not matched.any():
        raise ValueError("no common trials")
    results = {}
    arrays = {}
    for method, model in models.items():
        peer = predict(model, x, info, valid)
        scores = predict(model, gx, gi, gv)
        if method == "trees" and not np.array_equal(
            scores, cached(root, "trees")["gj"]
        ):
            raise ValueError("baseline changed")
        shifted = np.stack(
            [
                predict(model, view, info[idx], mask)
                for view, mask in zip(changed, ok, strict=True)
            ]
        )
        pool = np.r_[peer, shifted.ravel()]
        original = by_type(peer, info, parts["calibration"])[0]
        balanced = by_type(
            pool,
            np.concatenate([info] + [info[idx]] * len(ok)),
            np.r_[parts["calibration"], (ok & parts["calibration"][idx]).ravel()],
        )[0]
        group = {}
        for label, thresholds in (("original", original), ("augmented", balanced)):
            values = {}
            values["natural"] = by_type(peer, info, parts["heldout"], thresholds)[0]
            for level, trial in zip((0.0, *LEVELS), (peer[idx], *shifted), strict=True):
                groupmask = parts["heldout"][idx] & matched
                values[str(level)] = by_type(trial, info[idx], groupmask, thresholds)[0]
                print(method, label, level, summary(values[str(level)]), flush=True)
            disagreements, flags = by_type(scores, gi, gv, thresholds)
            print(
                method,
                label,
                "proposals",
                int(flags.sum()),
                len(np.unique(gi[flags, 0])),
                flush=True,
            )
            group[label] = {
                "operating": thresholds,
                "peer": values,
                "proxies": disagreements,
                "proposals": int(flags.sum()),
                "glyphs": len(np.unique(gi[flags, 0])),
            }
            arrays[f"{method}_{label}"] = flags
        arrays[method] = scores
        arrays[method + "_peer"] = peer
        arrays[method + "_shift"] = shifted
        results[method] = group
    directory = root / "terminals"
    path = directory / "jitter.npz"
    np.savez_compressed(path, **arrays)
    save_json(
        path.with_suffix(".json"),
        {
            "config": fingerprint(root),
            "inputs": {
                k: digest(directory / k / "jitter.json") for k in ("train", KEY)
            },
            "results": results,
            "scores": digest(path),
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("task", choices=("train", KEY, "test"))
    a = p.parse_args()
    if a.task == "test":
        report(a.root)
    else:
        prepare(a.root, a.task)
