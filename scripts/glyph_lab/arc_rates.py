"""Quantify the cost of tighter byte targets with the original candidate pool.

These are selection-stage estimates. They precede margin adjustment,
point ordering, motion fixes, aliasing and the independent full raster QA.
Keep the vetoes of the released build. New choices are not release fonts.
"""

import argparse
from pathlib import Path

import numpy as np
from arc_build import GROUPS, LIMIT, SOURCE
from arc_select import optimize
from arc_stage import OVERHEAD, prepare, report
from fit_roster import require
from pan_plan import digest, read, store


def load(masters, candidates):
    plan = read(masters / "assembly.json")
    style = plan["style"]
    tags = plan["groups"]["MJ"]["inputs"]
    excluded = {key: [] for key in GROUPS}
    for g, idx, label in plan["rejected"]:
        excluded[g].append((label, idx))
    data = prepare(candidates, style, tags, excluded)
    selected = {}
    for g, pool in data.items():
        row = plan["groups"][g]
        path = masters / g / "choice.tsv"
        require(
            row["inputs"] == tags and digest(path) == row["unordered_hashes"]["choice.tsv"],
            "choice manifest",
        )
        table = np.loadtxt(path, skiprows=1, dtype=int)
        bank = table[:, 1]
        chosen = (bank, pool.ids)
        for repair in row.get("motion_edits", []):
            gid = repair["gid"]
            # The fitting pass was unable to find another suitable shape.
            # Keep the same only surviving option for this glyph in all trials.
            pool.error[:, gid] = np.inf
            pool.error[bank[gid], gid] = 0.0
        require(
            np.array_equal(table[:, 0], pool.ids)
            and np.array_equal(table[:, 2], pool.size[chosen])
            and np.array_equal(table[:, 3], pool.keep[chosen])
            and np.array_equal(table[:, 4:], pool.score[chosen]),
            "stale candidate pool",
        )
        require(np.array_equal(bank, pool.select(plan["rate"])), "cannot reproduce selected budget")
        selected[g] = bank
    return plan, data, selected


def examine(data, selected, trial):
    counts = dict(swaps=0, lower=0, lower_001=0, lower_005=0, higher_001=0)
    for g, pool in data.items():
        base, new = selected[g], trial[g]
        change = pool.score[new, pool.ids] - pool.score[base, pool.ids]
        counts["swaps"] += int(np.sum(base != new))
        counts["lower"] += int(np.sum(change.min(1) < 0))
        counts["lower_001"] += int(np.sum(change.min(1) * 1000 <= -65534))
        counts["lower_005"] += int(np.sum(change.min(1) * 200 <= -65534))
        counts["higher_001"] += int(np.sum(change.max(1) * 1000 >= 65534))
    return counts


def lower_bound(data, selected):
    # Among these candidates, what is the minimum size if the fit cost
    # never increases for any GID? Include counter penalties in that cost.
    saving = 0
    count = 0
    for g, pool in data.items():
        index = (selected[g], pool.ids)
        size = pool.size[index]
        smaller = np.where(pool.error <= pool.error[index], pool.size, size).min(axis=0)
        count += int(np.sum(smaller < size))
        saving += int((size - smaller).sum())
    return dict(glyphs=count, bytes=saving)


def audit(masters, candidates):
    plan, data, selected = load(masters, candidates)
    style = plan["style"]
    overhead = OVERHEAD[style]
    targets = sorted(
        {LIMIT, plan["budget"], 120000000, 115000000, 110000000, 105000000, 100000000}, reverse=True
    )
    rows = []
    least = overhead + sum(
        int(np.where(np.isfinite(q.error), q.size, 2**29).min(axis=0).sum()) for q in data.values()
    )
    for budget in targets:
        if budget < least:
            continue
        chosen, used, rate = optimize(data, budget - overhead)
        result = report(style, data, chosen)
        require(used + overhead == result["estimate"], "invalid rate estimate")
        delta = examine(data, selected, chosen)
        if budget == plan["budget"]:
            require(
                not delta["swaps"]
                and all(result[i] == plan[i] for i in ("estimate", "mean", "min", "p01")),
                "different final choice",
            )
        rows.append(
            dict(budget=budget, rate=rate, **delta, **{k: v for k, v in result.items() if k != "groups"})
        )
    return dict(
        style=style,
        budget=plan["budget"],
        assembly=digest(masters / "assembly.json"),
        sha256=plan["preflight"][-1]["sha256"],
        weights=[300, 400, 500, 600, 700],
        px=128,
        minimum_bytes=least,
        same_or_lower_cost=lower_bound(data, selected),
        trials=rows,
    )


def verify(masters, info):
    plan = read(masters / "assembly.json")
    require(
        info["style"] == plan["style"]
        and info["budget"] == plan["budget"]
        and info["style"] in SOURCE
        and info["assembly"] == digest(masters / "assembly.json")
        and info["sha256"] == plan["preflight"][-1]["sha256"],
        "stale selection trial",
    )
    found = [t for t in info["trials"] if t["budget"] == plan["budget"]]
    require(
        len(found) == 1
        and not found[0]["swaps"]
        and found[0]["estimate"] == plan["estimate"]
        and found[0]["mean"] == plan["mean"],
        "missing baseline",
    )
    for t in info["trials"]:
        require(
            info["minimum_bytes"] <= t["estimate"] <= t["budget"] <= LIMIT
            and 0 <= t["lower_005"] <= t["lower_001"] <= t["lower"] <= t["swaps"],
            "invalid trial",
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("masters", "candidates", "output"):
        p.add_argument(key, type=Path)
    args = p.parse_args()
    result = audit(args.masters, args.candidates)
    verify(args.masters, result)
    for r in result["trials"]:
        print(r["budget"], r["estimate"], r["swaps"], r["lower_001"], round(r["mean"], 7), flush=True)
    print(result["same_or_lower_cost"], flush=True)
    store(args.output, result)
