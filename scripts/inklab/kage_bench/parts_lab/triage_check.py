"""Verify every native output. Inspection must not rewrite a single proposal."""

import argparse
import json
from pathlib import Path

import numpy as np
from sources import hash_of

from .transfer import check
from .triage import GROUPS, batch, predict, review


def verify(folder, run, model_file, learned):
    baseline = folder / run / "batch.jsonl"
    output = folder / run / "inspection.jsonl"
    check(hash_of(baseline) == learned["data"][run]["input"], "wrong cohort")
    model = json.loads(model_file.read_bytes())
    x = batch(folder, run)
    metrics = review(model, x)
    check(
        {**metrics, "input": hash_of(baseline)} == learned["data"][run],
        "incorrect metrics",
    )
    target = predict(model, x)
    largest = 0.0
    count = 0
    flagged = 0
    masked = 0
    with baseline.open() as a, output.open() as b:
        for source, actual in zip(map(json.loads, a), map(json.loads, b), strict=True):
            decision = actual.pop("inspection", None)
            check(source == actual, "model changed the KAGE reader")
            if not source.get("trials"):
                check(decision is None, "priority for missing root")
                masked += 1
                continue
            check(decision and x["codes"][count] == actual["omit"], "missing priority")
            score = np.array(decision["priority"])
            ref = target[count]
            check(
                score.shape == (2,) and np.max(np.abs(score - ref)) < 1e-9,
                "different priority",
            )
            check(decision["check"] == (ref >= model["cut"]).tolist(), "wrong branch")
            largest = max(largest, float(np.max(np.abs(score - ref))))
            count += 1
            flagged += int(any(decision["check"]))
    check(
        count == len(target) and flagged == metrics["triage"]["inspect"],
        "wrong inspection count",
    )
    return {
        "recognized": count,
        "absent": masked,
        "flagged": flagged,
        "maxDelta": largest,
        "native": hash_of(output),
    }


def stable(folder, run, compiled):
    """The score model was frozen before changing expf in the recognizer.

    Reproduce the model outputs on the new detector. Report any numerical
    drift, reordering of the queue and changes to the proposed definition.
    """
    old = folder / run / "inspection.jsonl"
    new = folder / run / "stable.jsonl"
    model = json.loads(compiled.read_bytes())
    x = batch(folder, run, "stable")
    logits = predict(model, x)
    previous = []
    recognized = 0
    eligible = 0
    shifts = 0
    drift = 0.0
    maximum = 0.0
    with old.open() as a, new.open() as b:
        for earlier, latest in zip(map(json.loads, a), map(json.loads, b), strict=True):
            check(earlier["omit"] == latest["omit"], "changed order")
            v = earlier.get("trials")
            w = latest.get("trials")
            check(bool(v) == bool(w), "changed availability")
            if not w:
                continue
            check(v[0]["kage"] == w[0]["kage"], "different first definition")
            check(
                earlier["inspection"]["check"] == latest["inspection"]["check"],
                "different suggestion",
            )
            shifts += int([k["kage"] for k in v] != [k["kage"] for k in w])
            native = latest["inspection"]
            scores = np.array(native["priority"])
            err = float(np.abs(scores - logits[recognized]).max())
            maximum = max(err, maximum)
            check(
                err < 1e-9
                and (logits[recognized] >= model["cut"]).tolist() == native["check"],
                "unexpected priority",
            )
            first = np.array(earlier["inspection"]["priority"])
            drift = max(drift, float(np.abs(scores - first).max()))
            previous.append(first.max())
            eligible += int(any(native["check"]))
            recognized += 1
    rank = np.argsort(-np.array(previous), kind="stable")
    now = np.argsort(-logits.max(1), kind="stable")
    budget = round(recognized / 10)
    return {
        "file": hash_of(new),
        "recognized": recognized,
        "flagged": eligible,
        "maxPriorityChange": drift,
        "maxDelta": maximum,
        "firstDefinitionChanges": 0,
        "decisionChanges": 0,
        "otherTrialChanges": shifts,
        "rankChanges": int(np.sum(rank != now)),
        "topTenReplacements": len(set(now[:budget]) - set(rank[:budget])),
    }


def audit(folder, compiled, out, include_stable):
    path = folder / "triage-report.json"
    train = json.loads(path.read_bytes())
    check(
        train["model"] == hash_of(compiled), "a different inspection model is installed"
    )
    report = {"report": hash_of(path), "compiled": hash_of(compiled), "checks": {}}
    for group in GROUPS:
        result = verify(folder, group, compiled, train)
        if include_stable:
            result["portable"] = stable(folder, group, compiled)
        print(group, result, flush=True)
        report["checks"][group] = result
    with out.open("x") as f:
        json.dump(report, f, indent=1, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("compiled", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--stable", action="store_true")
    args = p.parse_args()
    audit(args.folder, args.compiled, args.out, args.stable)
