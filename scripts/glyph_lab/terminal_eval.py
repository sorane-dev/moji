"""Measure recovery and unnecessary interventions separately for both directions.

The original endpoint of an MJ stroke provides the supervision. GJ's current
choice is used only to quantify disagreement or to simulate a swap. Neither
number measures whether a current GJ terminal is artistically correct.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fault_net import threshold
from metrics import save_json
from prepare import digest
from sklearn.metrics import roc_auc_score
from terminal_data import NAMES, PARTS, TYPES, dataset

OPS = 2
HEADS = NAMES[:OPS]
RATE = 0.01
RATES = (0.001, 0.005, RATE, 0.05)
VALID = "validation"
HOLD = ("test", "confirm", "reserve512", "gj")
EVAL = (VALID, *HOLD)


def prepare(root):
    # Use the master (not just each stroke crop) as the unit of separation.
    seen = {k: set() for k in ("id", "codepoint", "source", "kage")}
    paths = {}
    for part in PARTS:
        if part != "gj":
            rows = read(root / f"{part}.json")
            for k, already in seen.items():
                values = {r[k] for r in rows}
                if len(values) != len(rows) or already & values:
                    raise ValueError("reused calibration or training identity")
                already.update(values)
        paths[part] = digest(root / f"terminals/{part}/data.json")
    path = root / "terminals/train/indices.tsv"
    _, info, ok, _ = dataset(root, "train")
    use = np.flatnonzero(ok & (info[:, 2] < OPS))
    values = np.column_stack([use, info[use, 2:4]])
    np.savetxt(path, values, fmt="%d", delimiter="\t")
    save_json(
        root / "terminals/split.json",
        {
            "parts": paths,
            "training": digest(path),
            "heads": list(HEADS),
            "n": len(use),
            "rate": RATE,
            "budgets": list(RATES),
        },
    )
    print("visible training examples", len(use), flush=True)


def verify(root):
    file = root / "terminals/split.json"
    plan = read(file)
    if (
        plan["heads"] != list(HEADS)
        or plan["rate"] != RATE
        or plan["budgets"] != list(RATES)
        or plan["training"] != digest(root / "terminals/train/indices.tsv")
        or plan["parts"]
        != {p: digest(root / f"terminals/{p}/data.json") for p in PARTS}
    ):
        raise ValueError("changed endpoint controls")
    return digest(file)


def operating(neg, pos, cut):
    if not len(neg) or not len(pos) or cut < 0:
        raise ValueError("both endpoint types required")
    return {
        "cut": float(cut),
        "intact": len(neg),
        "swapped": len(pos),
        "false": int((neg > cut).sum()),
        "recovered": int((pos > cut).sum()),
        "false_rate": float((neg > cut).mean()),
        "recall": float((pos > cut).mean()),
    }


def by_type(scores, data, valid, bounds=None):
    if scores.shape != (len(data),) or not np.isfinite(scores).all():
        raise ValueError("invalid endpoint scores")
    flags = np.zeros(len(scores), bool)
    results = {}
    for i, name in enumerate(HEADS):
        rows = valid & (data[:, 2] == i)
        y = data[rows, 3].astype(int)
        z = scores[rows].astype(float)
        if not np.isin(y, (0, 1)).all() or not y.any() or y.all():
            raise ValueError("no two-way supervision")
        signed = np.where(y == 1, z, -z)
        item = {
            "n": len(y),
            "correct": int(((z > 0) == y).sum()),
            "auc": float(roc_auc_score(y, z)),
            "log_loss": float(np.logaddexp(0, -signed).mean()),
            "operating": {},
        }
        for rate in RATES:
            label = str(rate)
            choices = {}
            for key, desired in [("add", 1), ("remove", 0)]:
                v = z if desired else -z
                neg = v[y != desired]
                pos = v[y == desired]
                cut = (
                    max(0.0, threshold(neg, rate))
                    if bounds is None
                    else bounds[name]["operating"][label][key]["cut"]
                )
                op = operating(neg, pos, cut)
                choices[key] = op
                if rate == RATE:
                    flags[rows] |= (v > cut) & (y != desired)
            item["operating"][label] = choices
        results[name] = item
    return results, flags


def zones(info, valid):
    return valid & (info[:, 2] < OPS)


def grade(entry):
    # Score each direction, then each operation equally; preserve the
    # sparse operating points instead of tuning for overall accuracy.
    return float(
        np.mean(
            [
                0.35 * x["auc"]
                + 0.65
                * np.mean(
                    [
                        r["recall"]
                        for k in RATES
                        for r in x["operating"][str(k)].values()
                    ]
                )
                for x in entry.values()
            ]
        )
    )


def method(root, name, signals, metadata):
    folder = root / "terminals" / name
    folder.mkdir(parents=True, exist_ok=True)
    checked = verify(root)
    valid = None
    outcomes = {}
    target = {}
    for part in EVAL:
        _, info, keep, _ = dataset(root, part)
        scores = signals[part]
        row, flags = by_type(scores, info, keep, valid)
        if part == VALID:
            valid = row
        baseline = zones(info, keep)
        ids = info[:, 0].astype(int)
        events = {
            "candidates": int(flags.sum()),
            "glyphs": len(np.unique(ids[flags])),
            "eligible": int(baseline.sum()),
            "with_trials": len(np.unique(ids[baseline])),
        }
        outcomes[part] = {"rates": row, "changes": events}
        target[part] = scores
        target[f"{part}_alert"] = flags
        print(
            name,
            part,
            events["glyphs"],
            [
                (
                    k,
                    round(item["auc"], 4),
                    [
                        (q["recovered"], q["swapped"], q["false"], q["intact"])
                        for q in item["operating"][str(RATE)].values()
                    ],
                )
                for k, item in row.items()
            ],
            flush=True,
        )
    p = folder / "evidence.npz"
    np.savez_compressed(p, **target)
    summary = {
        "source": checked,
        "data": metadata,
        "trial": name,
        "grade": grade(valid),
        "results": outcomes,
        "scores": digest(p),
        "heads": list(HEADS),
        "types": list(TYPES[:OPS]),
    }
    save_json(folder / "audit.json", summary)
    return summary


def images(root, part):
    # 8 ordered 48x48 crops at two scales. Each reference is rendered using
    # its own contours, not the labels that define the binary intervention.
    ink, info, keep, _ = dataset(root, part)
    return ink, info, zones(info, keep)


def features(batch):
    result = []
    diff = []
    for j in (0, 4):
        left, right, context, guide = (
            batch[:, i].astype(np.float32) / 255 for i in range(j, j + 4)
        )
        key = np.abs(right - left)
        total = key.sum((1, 2)).clip(0.01)
        overlap = (np.abs(left - guide) - np.abs(right - guide)).sum((1, 2)) / total
        diff.append(overlap)
        local = []
        for a in (left, right, context, guide, key, np.abs(guide - context)):
            b = a[:, 8:40, 8:40]
            local.append(b.reshape(len(b), 4, 8, 4, 8).mean((2, 4)).reshape(len(b), 16))
        for field in (context, guide, left, right, guide - context):
            local.append(((key * field).sum((1, 2)) / total)[:, None])
            for r in (2, 5, 11):
                region = field[:, 24 - r : 24 + r, 24 - r : 24 + r]
                local.append(region.mean((1, 2))[:, None])
        result.extend([*local, total[:, None], overlap[:, None]])
    return np.column_stack(result), np.mean(diff, 0)


def evidence(root, part):
    raw, rows, keep = images(root, part)
    blocks = [features(raw[i : i + 256]) for i in range(0, len(raw), 256)]
    x, score = (np.concatenate(z) for z in zip(*blocks, strict=True))
    return x, score, rows, keep


def estimators(x, rows, keep):
    from sklearn.ensemble import HistGradientBoostingClassifier

    models = []
    for i, name in enumerate(HEADS):
        mask = keep & (rows[:, 2] == i)
        model = HistGradientBoostingClassifier(
            learning_rate=0.075,
            max_iter=150,
            max_leaf_nodes=17,
            random_state=1001 + i,
            l2_regularization=0.6,
            early_stopping=False,
        )
        models.append(model.fit(x[mask], rows[mask, 3].astype(int)))
    return models


def predict(models, feats, info, ok):
    score = np.zeros(len(info))
    for i, model in enumerate(models):
        mask = ok & (info[:, 2] == i)
        score[mask] = model.decision_function(feats[mask])
    return score


def classical(root):
    start = monotonic()
    verify(root)
    x, _, rows, keep = evidence(root, "train")
    print(
        "training", int(keep.sum()), x.shape, round(monotonic() - start, 2), flush=True
    )
    models = estimators(x, rows, keep)
    control = {}
    candidate = {}
    for part in EVAL:
        feats, base, info, ok = evidence(root, part)
        control[part] = base
        candidate[part] = predict(models, feats, info, ok)
    method(root, "pixel", control, {"context": False})
    method(root, "trees", candidate, {"context": True, "leaves": 17, "iterations": 150})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=("split", "baseline"))
    a = p.parse_args()
    (prepare if a.stage == "split" else classical)(a.root)
