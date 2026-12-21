"""Evaluate direction-specific terminal edits on independent GJ IDs."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from gj_cursive import RECORDED, VISUAL

EXISTING = {"gj001808", "gj002662", "gj006030"}


def alignment_metrics(trials):
    stats = Counter()
    for measurement, outcome in trials:
        if not measurement:
            continue
        stats["total"] += 1
        stats["raw_local"] += measurement["raw"]
        fit = measurement["fit"]
        if fit:
            stats["measurable"] += 1
            transform = fit["fit"]
            stats["shifted"] += bool(transform["dx"] or transform["dy"])
            stats["width_adjusted"] += bool(transform["width"])
        profile = measurement.get("profile")
        if profile:
            stats["profile_measured"] += 1
            if profile["improved"]:
                stats["profile_improved"] += 1
                if not measurement["aligned"] and not measurement["raw"]:
                    stats["profile_only"] += 1
                    stats[f"profile_only_{outcome}"] += 1
        if measurement["aligned"] and not measurement["raw"]:
            stats["additional_local"] += 1
            stats[f"additional_{outcome}"] += 1
    return stats


def catalog_metrics(rows):
    return alignment_metrics(
        (measurement, outcome)
        for row in rows
        for measurement, (_, _, outcome) in zip(
            row.get("merge", {}).get("measurements", []),
            row.get("merge", {}).get("trials", []),
        )
    )


def merge_metrics(rows, family="curve"):
    controls = [r.get("bar", {}) for r in rows] if family == "bar" else rows
    split = [r for r in controls if "reconstructed" in r]
    negatives = [
        r
        for r in rows
        if any(m.get("family") == family for m in r["clean"].get("measurements", []))
    ]
    recovered = sum(r["recovered"] for r in split)
    wrong = sum(r["wrong"] for r in split)
    changed = sum(r["clean"]["edit"] is not None for r in negatives)
    return {
        "positive": len(split),
        "alignment": alignment_metrics(
            (r.get("measurement"), r["outcome"]) for r in split
        ),
        "geometry": sum(r["reconstructed"] for r in split),
        "outcomes": Counter(r["outcome"] for r in split),
        "self_outcomes": Counter(r["self_outcome"] for r in split),
        "only_self": sum(
            r["self_outcome"] == "pass" and r["outcome"] != "pass" for r in split
        ),
        "recovered": recovered,
        "wrong": wrong,
        "negative": len(negatives),
        "changed": changed,
        "pass": passes(len(split), len(negatives), recovered, wrong, changed),
    }


def passes(positive, negative, recovered, wrong, changed):
    return (
        min(positive, negative) >= 100
        and recovered * 10 >= 3 * positive
        and wrong * 100 <= positive
        and changed * 100 <= negative
    )


def measure(positive, negative):
    # Positive examples have a damaged tail. Negatives naturally use that tail.
    recovered = sum(r["repair_choice"] == r["expected"] for r in positive)
    wrong = sum(r["repair_choice"] not in (None, r["expected"]) for r in positive)
    changed = sum(r["clean_choice"] == r["from"] for r in negative)
    return {
        "positive": len(positive),
        "negative": len(negative),
        "recovered": recovered,
        "wrong": wrong,
        "changed": changed,
        "pass": passes(len(positive), len(negative), recovered, wrong, changed),
    }


def evaluate(audit):
    results = audit["results"]
    ids = {r["id"] for r in results}
    if len(ids) != 2709 or len(results) != len(ids) or not EXISTING <= ids:
        raise ValueError("expected the complete 2709-item GJ catalog")
    controls = {}
    seen = set()
    cursive = {f"gj{n:06}" for n in RECORDED | VISUAL}
    for r in audit["controls"]:
        name = r["id"]
        key = (name, r["kind"])
        if key in seen or name in ids:
            raise ValueError(f"duplicate or overlapping control {key}")
        seen.add(key)
        if name in cursive:
            continue
        direction = (r["kind"], r["from"], r["expected"])
        split = int(name[2:]) % 2
        controls.setdefault(direction, [[], []])[split].append(r)

    merge_controls = [[], []]
    merge_ids = set()
    for r in audit.get("merge_controls", []):
        name = r["id"]
        if name in merge_ids or name in ids:
            raise ValueError(f"duplicate or overlapping merge control {name}")
        merge_ids.add(name)
        if name not in cursive:
            merge_controls[int(name[2:]) % 2].append(r)
    merge_tests = {
        family: [merge_metrics(rows, family) for rows in merge_controls]
        for family in ("curve", "bar")
    }
    scores = {}
    allowed = set()
    for direction, parts in sorted(controls.items()):
        kind, before, after = direction
        opposite = controls.get((kind, after, before), [[], []])
        tests = [measure(p, n) for p, n in zip(parts, opposite)]
        scores[f"{kind} {before}->{after}"] = tests
        if all(test["pass"] for test in tests):
            allowed.add(direction)

    groups = defaultdict(list)
    proposals = []
    for row in results:
        name = row["id"]
        if name in EXISTING:
            groups["existing"].append(name)
        elif name in cursive:
            groups["cursive"].append(name)
        elif row.get("merge", {}).get("edit"):
            # Only suggest an edit if its own family passed both splits.
            edit = row["merge"]["edit"]
            tests = merge_tests.get(edit.get("family"))
            if tests and all(t["pass"] for t in tests) and row["decision"] == "keep":
                proposals.append(row)
                groups["proposal"].append(name)
            else:
                groups["unsupported_merge"].append(name)
        elif row["decision"] == "keep":
            groups["no_trial_passed" if row["tested"] else "no_eligible_stroke"].append(
                name
            )
        else:
            edit = row["edit"]
            if (edit["kind"], edit["from"], edit["tail"]) in allowed:
                proposals.append(row)
                groups["proposal"].append(name)
            else:
                groups["unsupported_direction"].append(name)
    return {
        "phase": audit["phase"],
        "directions": scores,
        "merge_tests": merge_tests["curve"],
        "bar_tests": merge_tests["bar"],
        "catalog_alignment": catalog_metrics(results),
        "priority_alignment": catalog_metrics(
            r for r in results if r.get("priority_merge", "merge" in r)
        ),
        "merge_trials": Counter(
            outcome
            for r in results
            for _, _, outcome in r.get("merge", {}).get("trials", [])
        ),
        "decisions": {k: len(v) for k, v in groups.items()},
        "ids_by_decision": groups,
        "proposals": proposals,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(json.loads(args.audit.read_text())), indent=2))
