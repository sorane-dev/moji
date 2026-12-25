"""Compare inspection workloads on intact and counterfactually edited GJ.

The score shown is the gap above the relevant fold's calibrated cut, divided
by the interquartile range of calibration scores. Compare every network under
the same workload protocol, including a recalibrated, unadapted MJ network.
"""

import argparse
import csv
from pathlib import Path

import numpy as np
import torch
from comparison import read
from fault_audit import coordinates, read_omissions, residual
from fault_net import AREA, CELL, SIDE, labels, load, peak, predict, threshold
from metrics import save_json
from omission_data import FOLDS, indices, open_data
from omission_net import BUDGETS, RATE, file, trained
from prepare import digest

METHODS = ("direct", "registered", "mj_blind", "mj_paired", "blind", "paired")
PRIMARY = "paired"


def infer(root, key, fold):
    if key == "direct":
        return lambda x: residual((x[0], x[1], x[1]))
    if key == "registered":
        return residual
    model = (
        load(root, key[3:]) if key.startswith("mj_") else trained(root, key, fold)[0]
    )
    return lambda x: predict(model, x)


def metrics(current, modified, answers, ready, valid, use, cut):
    n = np.arange(len(current))
    matched = answers[(n, *coordinates(modified))] > 0
    group = use & valid
    include = group & ready
    a, b = peak(current), peak(modified)
    clean = a > cut
    found = b > cut

    def count(x):
        return int(np.count_nonzero(include & x))

    return {
        "n": int(group.sum()),
        "clipped": int((use & ~valid).sum()),
        "alerts": int((clean & group).sum()),
        "alerts_all": int((clean & use).sum()),
        "eligible": int(include.sum()),
        "localized": count(matched),
        "detected": count(found),
        "found_at_change": count(found & matched),
        "new": count(~clean & found),
        "new_at_change": count(~clean & found & matched),
        "raised": count(b > a),
        "raised_at_change": count((b > a) & matched),
    }


def subset(arrays, idx):
    return tuple(x[idx] for x in arrays)


def crossfit(root, key, doc, original, omitted, second):
    n = len(original[0])
    shape = (n, 2, SIDE, SIDE)
    before, after, repeat = [np.zeros(shape, np.float32) for _ in range(3)]
    info = []
    levels = {str(p): np.empty(n, np.float32) for p in BUDGETS}
    scales = np.zeros(n, np.float32)
    for fold in range(FOLDS):
        _, val, test = indices(doc, fold)
        func = infer(root, key, fold)
        calibration = peak(func(subset(original, val)))
        q = np.quantile(calibration, [0.25, 0.75])
        width = float(q[1] - q[0])
        if width <= 0:
            raise ValueError("no score range")
        scales[test] = width
        checks = {"n": len(val), "held_back": len(test), "width": width, "cuts": {}}
        for p in BUDGETS:
            cut = threshold(calibration, p)
            checks["cuts"][str(p)] = cut
            levels[str(p)][test] = cut
        if key in ("paired", "blind"):
            path = file(root, key, fold).with_suffix(".json")
            stamp = read(path)
            selected = stamp["history"][stamp["chosen"]]
            if any(
                selected["rates"][k]["threshold"] != v
                for k, v in checks["cuts"].items()
            ):
                raise ValueError("calibration threshold mismatch")
            checks.update(epoch=stamp["chosen"], source=digest(path))
        info.append(checks)
        for x, z in zip(
            (original, omitted, second), (before, after, repeat), strict=True
        ):
            z[test] = func(subset(x, test))
    if not np.all(scales > 0):
        raise ValueError("unassigned test controls")
    return (before, after, repeat), levels, scales, info


def save_ranking(
    root,
    key,
    rows,
    doc,
    scores,
    level,
    width,
    matches,
    visible,
    destination="omission",
    primary=PRIMARY,
):
    folder = root / destination
    adjusted = [
        (values - level[:, None, None, None]) / width[:, None, None, None]
        for values in scores
    ]
    arrays = folder / f"rank-{key}.npz"
    np.savez_compressed(
        arrays, current=adjusted[0], omitted=adjusted[1], repeat=adjusted[2]
    )
    if key != primary:
        return
    order = np.argsort(-peak(adjusted[0]), kind="stable")
    sign, y, x = coordinates(adjusted[0])
    a, b = peak(adjusted[0]), peak(adjusted[1])
    ranked = []
    with (folder / "gj-order.csv").open("w", encoding="utf-8", newline="") as f:
        out = csv.writer(f)
        out.writerow(
            [
                "rank",
                "id",
                "cursive",
                "held_back",
                "clipped",
                "margin_iqr",
                "alert",
                "x128",
                "y128",
                "action",
            ]
        )
        for rank, i in enumerate(order):
            row = rows[i]
            out.writerow(
                [
                    rank + 1,
                    row["id"].upper(),
                    row["cursive"],
                    doc["fold"][i],
                    not doc["valid"][i],
                    float(a[i]),
                    a[i] > 0,
                    x[i] * CELL,
                    y[i] * CELL,
                    "check_missing" if not sign[i] else "check_extra",
                ]
            )
    for i, row in enumerate(rows):
        ranked.append(
            {
                "id": row["id"],
                "valid": doc["valid"][i],
                "visible": bool(visible[i]),
                "fold": doc["fold"][i],
                key: {
                    "flagged": bool(a[i] > 0),
                    "omission_localized": bool(matches[i]),
                    "detected": bool(b[i] > 0),
                },
            }
        )
    save_json(
        folder / "gj.json",
        {
            "winner": key,
            "rows": ranked,
            "source": digest(arrays),
            "folds": digest(root / "omission/data.json"),
        },
    )


def audit(root, threads):
    torch.set_num_threads(threads)
    rows, data, altered, doc = open_data(root)
    current = (data["edited"], data["ref"], data["warped"])
    challenge, description = read_omissions(root, data)
    repeat = (altered["changed"][0], data["ref"], altered["aligned"][0])
    valid = np.asarray(doc["valid"])
    if set(description["clipped"]) != set(np.flatnonzero(~valid)):
        raise ValueError("original and omission clipping differ")
    cursive = np.asarray([r["cursive"] for r in rows])
    alternate = np.asarray(description["stroke"]) != np.asarray(doc["indices"][0])
    regions = {"all": np.ones(len(rows), bool), "regular": ~cursive, "cursive": cursive}
    primary = labels(current[0], challenge[0])
    answer = labels(current[0], repeat[0])
    visible = primary.sum((1, 2, 3)) >= AREA
    keep = alternate & np.asarray(doc["eligible"][0])
    result = {}
    for key in METHODS:
        predictions, levels, scales, info = crossfit(
            root, key, doc, current, challenge, repeat
        )
        base, trial, extra = predictions
        outcomes = {}
        for budget, cut in levels.items():
            row = {
                k: metrics(base, trial, primary, visible, valid, use, cut)
                for k, use in regions.items()
            }
            row["different_stroke"] = metrics(
                base, extra, answer, keep, valid, regions["all"], cut
            )
            outcomes[budget] = row
        result[key] = {"calibration": info, "budgets": outcomes}
        matched = primary[(np.arange(len(rows)), *coordinates(trial))] > 0
        save_ranking(
            root,
            key,
            rows,
            doc,
            predictions,
            levels[str(RATE)],
            scales,
            matched,
            visible,
        )
        print(key, outcomes[str(RATE)]["all"], flush=True)
    save_json(
        root / "omission/report.json",
        {
            "methods": result,
            "primary": PRIMARY,
            "source": digest(root / "omission/data.json"),
            "challenge": digest(root / "fault/omissions/dataset.json"),
            "rate": RATE,
        },
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--threads", default=1, type=int)
    a = ap.parse_args()
    audit(a.root, a.threads)
