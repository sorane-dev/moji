"""Validate wider evidence, then reopen the OTF at every input budget.

The independent cohort motivated this ablation. The audit cohort was
reserved subsequently, before any of its results were known. Keep both.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from adaptive import ranking
from adaptive_study import acquire
from comparison import read
from confidence import IMPORTANCE
from fusion_study import readings, schedule, store
from large_input import QUERY
from metrics import save_json
from peer_guard import GROUP, WEIGHTS, Guard, policy
from peer_request import LEVELS, revise
from peer_request import policy as previous
from peer_request_study import prepare, report
from peer_retry import correct
from prepare import digest
from quality import compare
from scale_data import teach
from single_precision import render

BUDGETS = (0.25, 0.5, 1.0, 1.5, 2.0)


def calibrate(root):
    inspector = Guard()
    teacher, _, _, batch, _, scores = prepare(root, "validation", inspector)
    data = inspector.evidence()
    prior = scores[previous(root)[0]]
    reference = {s: teach(teacher, s) for s in QUERY}
    inks, _, clip = render(batch, "mj", QUERY)
    actual = compare(reference, inks, clip, teacher.ids)
    errors = np.array(
        [
            [
                [r[str(s)]["changed"] or r[str(s)]["overflow"], r[str(s)]["lost"]]
                for s in QUERY
            ]
            for r in actual["rows"]
        ],
        bool,
    )
    n = len(teacher.ids)
    print(
        "validation",
        n,
        "probes",
        (data > 0).sum(0),
        "corrective",
        ((data > 0) & errors[:, :, 0]).sum(0),
        flush=True,
    )
    tests = []
    for weight in WEIGHTS:
        ranks = ranking(prior + weight * data)
        history = []
        loss = 0.0
        for frac in LEVELS:
            missing = ranks >= round(n * frac)
            untouched, lost = (
                int((missing & errors[:, :, k]).any(1).sum()) for k in (0, 1)
            )
            history.append([n - untouched, lost])
            loss += (untouched + IMPORTANCE * lost) * (1.0 + 3 * frac**2)
        tests.append({"weight": weight, "validation": history, "loss": loss})
        print(weight, round(loss, 3), history, flush=True)
    print(policy(root, create=tests), flush=True)


def run(root, part):
    start = monotonic()
    weight, token = policy(root)
    dest = root / GROUP / part
    dest.mkdir(exist_ok=True)
    inspector = Guard()
    teacher, order, raw, batch, goals, scores = prepare(root, part, inspector)
    votes = inspector.evidence()
    n = len(raw)
    prior = scores[previous(root)[0]]
    adjusted = prior + weight * votes
    ranks = ranking(adjusted)
    req = {
        "order": order,
        "selection": token,
        "rank": ranks.tolist(),
        "scores": adjusted.tolist(),
        "previous": ranking(prior).tolist(),
        "probes": votes.tolist(),
    }
    if (dest / "requests.json").exists() and read(dest / "requests.json") != req:
        raise ValueError("changed adaptive request plan")
    save_json(dest / "requests.json", req)
    print(part, "eligible", (votes > 0).sum(0), flush=True)
    plans = {f"q{round(100 * f):03d}": schedule(ranks, round(n * f)) for f in BUDGETS}
    if part == "audit":
        plans["fixed24"] = {s: np.arange(n if s == 24 else 0) for s in QUERY}
    assess(dest,plans,order,token,teacher,raw,batch,goals,start,part)


def assess(dest,plans,order,token,teacher,raw,batch,goals,start,part):
    """Apply only the acquired masks; evaluate after writing a genuine font."""
    results = {}
    for key, requested in plans.items():
        path = dest / f"{key}.json"
        vectors = dest / f"{key}.json.gz"
        font = dest / f"{key}.otf"
        settings = {
            "selection": token,
            "request": digest(dest / "requests.json"),
            "positions": {str(k): v.tolist() for k, v in requested.items()},
        }
        if not path.exists():
            actual = readings(raw, requested, acquire(teacher, requested))
            first, edits = revise(batch, goals, actual)
            out, extra, unresolved = correct(first, actual)
            store(dest, key, out)
            audit, summary = report(teacher, out, requested, font=font)
            if summary["unresolved"] != [teacher.ids[k] for k in unresolved]:
                raise ValueError("regression on supplied images")
            summary.update(recovered=len(extra), updated=len(set(edits + extra)))
            audit.update(
                config=settings,
                corrected=extra,
                revised=edits,
                stats=summary,
                paths=digest(vectors),
                font=digest(font),
            )
            save_json(path, audit)
        audit = read(path)
        if (
            audit["config"] != settings
            or audit["paths"] != digest(vectors)
            or audit["font"] != digest(font)
            or [r["id"] for r in audit["rows"]] != teacher.ids
        ):
            raise ValueError("stale adaptive comparison")
        result = results[key] = audit["stats"]
        save_json(
            dest / "summary.json",
            {"ordering": order, "selection": token, "results": results},
        )
        print(
            part,
            key,
            result["five"],
            result["observed"],
            result["misses"],
            result["lost"],
            result["requests"],
            result["unresolved"][:3],
            round(monotonic() - start, 1),
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=("select", "audit", "independent", "gj"))
    a = p.parse_args()
    torch.set_num_threads(1)
    if a.part == "select":
        calibrate(a.root)
    else:
        run(a.root, a.part)
