"""Which component, if either, should a proofreader inspect first?

Train on the 3,395 learning roots. The question is whether a component
*class* and its direction match the source program. A positional variant
is a different task. Use no codepoint, original component or teacher
picture at inference. Keep low-IoU and original alternatives as controls.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.stats import binomtest
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sources import hash_of

from .form_train import reference
from .transfer import check, names, symbol

GROUPS = ("learn", "val", "test", "extra")


def slot(scan, j):
    first, *rest = scan["trials"]
    chosen = first["draft"]["parts"][j]["name"]
    found = scan["parts"][j]
    selected = next(x for x in found if x["placement"]["name"] == chosen)
    key = selected["scalar"]
    same = [c for c in found if c["scalar"] == key]
    rivals = [c for c in found if c["scalar"] != key]

    def high(group, k):
        return max((v[k] for v in group), default=0.0)

    strength = [high(same, k) for k in ("neural", "shape", "score")]
    behind = [
        max(-0.3, min(0.3, y - high(rivals, k)))
        for k, y in zip(("neural", "shape", "score"), strength, strict=True)
    ]
    opponents = [r for r in rest if ord(symbol(r["draft"]["parts"][j]["name"])) != key]
    lead = first["fitted"]["likeness"]
    gap = min((lead - r["fitted"]["likeness"] for r in opponents), default=0.12)
    h = scan["horizontal"]
    role = high(same, "role")
    return [
        *strength,
        *behind,
        np.log1p(role),
        np.log1p(selected["total"]),
        (role + 0.25) / (selected["total"] + 1),
        min(len(same), 8),
        min(0.5, 1.0 - h if scan["axis"] == 0 else h),
        first["fitted"]["iou"],
        lead,
        lead - first["initial"]["likeness"],
        float(bool(opponents)),
        np.clip(gap, -0.12, 0.12),
    ]


def expected(group):
    if group == "learn":
        yield from reference()
    else:
        labels, truth = names(group)
        for u, (axis, a, b) in zip(labels, truth, strict=True):
            yield int(u), int(axis == "tb"), [a, b]


def batch(folder, group, stage="batch"):
    marks = []
    with (folder / group / (stage + ".jsonl")).open() as f:
        for (u, axis, labels), row in zip(
            expected(group), map(json.loads, f), strict=True
        ):
            check(row["omit"] == u, "different source")
            if not row.get("trials"):
                marks.append((u, None, None, None))
                continue
            parts = row["trials"][0]["draft"]["parts"]
            correct = [
                x == symbol(y["name"]) and axis == row["axis"]
                for x, y in zip(map(symbol, labels), parts, strict=True)
            ]
            alternate = []
            has_rival = []
            for j in range(2):
                found = next(
                    (
                        v
                        for v in row["parts"][j]
                        if v["scalar"] != ord(symbol(parts[j]["name"]))
                    ),
                    None,
                )
                has_rival.append(found is not None)
                alternate.append(
                    bool(
                        found
                        and found["scalar"] == ord(symbol(labels[j]))
                        and axis == row["axis"]
                    )
                )
            marks.append(
                (u, [slot(row, 0), slot(row, 1)], correct, alternate, has_rival)
            )
    arr = [q for q in marks if q[1] is not None]
    x = np.array([q[1] for q in arr], float)
    check(np.all(np.isfinite(x)), "feature")
    errors = ~np.array([q[2] for q in arr])
    return {
        "n": len(marks),
        "x": x,
        "y": errors,
        "codes": np.array([q[0] for q in arr]),
        "runner": np.array([q[3] for q in arr]),
        "present": np.array([q[4] for q in arr]),
    }


def predict(model, b):
    return np.asarray(b["x"]) @ model["coef"] + model["intercept"]


def fit(a, dev):
    x, y = a["x"], a["y"]
    z = x.reshape((-1, x.shape[-1]))
    offset = z.mean(0)
    scale = z.std(0).clip(0.01)
    fitted = LogisticRegression(C=0.08, max_iter=2500, tol=1e-9).fit(
        (z - offset) / scale, y.ravel()
    )
    w = fitted.coef_[0] / scale
    spec = {
        "version": 1,
        "coef": w.tolist(),
        "intercept": float(fitted.intercept_[0] - np.dot(offset, w)),
    }
    ordered = np.sort(predict(spec, dev).max(1))
    n = round(len(ordered) / 10)
    spec["cut"] = float((ordered[-n] + ordered[-n - 1]) * 0.5)
    return spec


def review(model, x):
    codes = x["codes"]
    error = x["y"].any(1)
    proposed = predict(model, x)
    score = proposed.max(1)
    rows = np.arange(len(codes))
    picked = proposed.argmax(1)
    isolated = x["y"][rows, picked]
    replace = x["runner"][rows, picked] & ~x["y"][rows, 1 - picked]
    iou = x["x"][:, 0, 11]

    def stats(select):
        return {
            "inspect": int(select.sum()),
            "found": int((select & error).sum()),
            "remaining": int((~select & error).sum()),
            "falseAlerts": int((select & ~error).sum()),
            "directedToWrongPart": int((select & isolated).sum()),
            "runnerWouldRepairPair": int((select & error & replace).sum()),
            "runnerWouldChangeCorrectPair": int(
                (select & ~error & x["present"][rows, picked]).sum()
            ),
            "overlapOver60": int((select & error & (iou >= 0.60)).sum()),
        }

    measures = {}
    kept = {}
    for key, metric in [
        ("distance", 1 - iou),
        ("retrieval", 1 - x["x"][:, :, 2].min(1)),
        ("proposed", score),
    ]:
        priority = np.argsort(-metric, kind="stable")
        budgets = {}
        for level in (5, 10, 20):
            box = np.zeros(len(metric), bool)
            box[priority[: round(len(priority) * level / 100)]] = True
            budgets[str(level)] = stats(box)
            if level == 10:
                kept[key] = box & error
        measures[key] = {
            "averagePrecision": average_precision_score(error, metric),
            "auc": roc_auc_score(error, metric),
            "budget": budgets,
        }
    consider = score >= model["cut"]
    marked = proposed >= model["cut"]
    both = marked.all(1)
    matched = {}
    for name, cells in kept.items():
        if name == "proposed":
            continue
        first = int((cells & ~kept["proposed"]).sum())
        second = int((~cells & kept["proposed"]).sum())
        matched[name] = {
            "baselineOnly": first,
            "proposedOnly": second,
            "shared": int((cells & kept["proposed"]).sum()),
            "exactTwoSided": binomtest(first, first + second).pvalue
            if first + second
            else 1.0,
        }
    return {
        "total": x["n"],
        "predicted": len(score),
        "missing": x["n"] - len(score),
        "mismatch": int(error.sum()),
        "onePart": int((x["y"].sum(1) == 1).sum()),
        "order": measures,
        "topTenPairs": matched,
        "flaggedBoth": stats(both),
        "flaggedOne": stats(consider & ~both),
        "old": stats(iou < 0.60),
        "triage": stats(consider),
        "any": stats((iou < 0.60) | consider),
    }


def run(folder, report, output):
    sets = {g: batch(folder, g) for g in GROUPS}
    for group in GROUPS:
        for other in GROUPS:
            if group != other:
                check(
                    not set(sets[group]["codes"]).intersection(sets[other]["codes"]),
                    "reused target",
                )
    model = fit(sets["learn"], sets["val"])
    results = {}
    for g, v in sets.items():
        r = review(model, v)
        r["input"] = hash_of(folder / g / "batch.jsonl")
        results[g] = r
        print(
            g,
            r["total"],
            r["predicted"],
            r["mismatch"],
            r["old"]["found"],
            r["triage"],
            flush=True,
        )
        print(
            [
                (key, round(row["averagePrecision"], 4), row["budget"]["10"]["found"])
                for key, row in r["order"].items()
            ]
        )
    output.write_text(json.dumps(model, separators=(",", ":"), allow_nan=False) + "\n")
    payload = {"model": hash_of(output), "data": results}
    report.write_text(json.dumps(payload, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dir", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    run(args.dir, args.report, args.out)
