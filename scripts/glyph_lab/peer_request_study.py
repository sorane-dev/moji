"""Compare acquisition budgets on new peers, then on the complete GJ set."""

import argparse
import gzip
import json
from hashlib import sha256
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from adaptive import ranking
from adaptive_study import acquire
from comparison import read
from confidence import IMPORTANCE
from fusion_study import readings, schedule, store
from large_input import QUERY, SIDE
from metrics import save_json
from peer_request import GROUP, LEVELS, RANKS, policy, process, revise
from quality import compare
from scale_data import teach
from single_precision import render
from transfer_data import batches, inventory
from transfer_net import GROUP as BASE
from transfer_net import LABEL as SINGLE
from transfer_net import plan
from transfer_study import cohort


def prepare(root, part, inspector=None):
    teacher, order = cohort(root, part)
    hashes = inventory(root, part)["hashes"]
    raw = teach(teacher, SIDE)

    def inputs():
        for j, ids, batch, fields in batches(root, part):
            if ids != teacher.ids[j : j + len(ids)] or any(
                sha256(x.tobytes()).hexdigest() != hashes[v]
                for x, v in zip(raw[j : j + len(ids)], ids, strict=True)
            ):
                raise ValueError("wrong input")
            yield j, batch, fields

    paths, _, predicted, scores = process(
        root, raw, cached=inputs(), verbose=True, inspector=inspector
    )
    previous = root / BASE / part
    with gzip.open(previous / f"{SINGLE}.json.gz", "rt") as f:
        if (
            json.load(f) != paths
            or read(previous / "summary.json")["selection"] != plan(root)[1]
        ):
            raise ValueError("the initial font changed")
    return teacher, order, raw, paths, predicted, scores


def calibrate(root):
    folder = root / GROUP
    folder.mkdir(exist_ok=True)
    teacher, _, _, paths, _, scores = prepare(root, "validation")
    n = len(teacher.ids)
    masks, _, over = render(paths, "mj", QUERY)
    data = compare({s: teach(teacher, s) for s in QUERY}, masks, over, teacher.ids)
    errors = np.asarray(
        [
            [
                [r[str(s)]["changed"] or r[str(s)]["overflow"], r[str(s)]["lost"]]
                for s in QUERY
            ]
            for r in data["rows"]
        ],
        bool,
    )
    results = {}
    for key in RANKS:
        ranks = ranking(scores[key])
        log = []
        loss = 0.0
        for budget in LEVELS:
            remain = ranks >= round(budget * n)
            misses, lost = [
                int((remain & errors[:, :, j]).any(1).sum()) for j in (0, 1)
            ]
            log.append([n - misses, lost])
            loss += (1 + budget**2 * 3) * (misses + IMPORTANCE * lost)
        results[key] = {"loss": loss, "validation": log}
        print(key, round(loss, 2), [q[0] for q in log], flush=True)
    print(policy(root, create=results), flush=True)


def report(teacher, paths, shots, *, font=None):
    actual, nbytes, outside = render(paths, "mj", (*QUERY, SIDE), out=font)
    targets = {s: teach(teacher, s) for s in (*QUERY, SIDE)}
    audit = compare(targets, actual, outside, teacher.ids)
    audit["bytes"] = nbytes
    counts = [len(shots[s]) for s in QUERY]
    requested = {s: set(indices) for s, indices in shots.items()}
    fail = []
    for i, r in enumerate(audit["rows"]):
        if any(
            (s == SIDE or i in requested[s])
            and (r[str(s)]["changed"] or r[str(s)]["overflow"])
            for s in (*QUERY, SIDE)
        ):
            fail.append(r["id"])
    return audit, {
        "n": len(teacher.ids),
        "five": audit["passed"],
        "observed": len(teacher.ids) - len(fail),
        "misses": [audit["sizes"][str(s)]["changed"] for s in (*QUERY, SIDE)],
        "lost": [audit["sizes"][str(s)]["lost"] for s in (*QUERY, SIDE)],
        "native": audit["sizes"]["512"]["iou"],
        "requests": counts,
        "pixels": sum(s * s * len(ids) for s, ids in shots.items()),
        "unresolved": fail,
    }


def run(root, part):
    start = monotonic()
    folder = root / GROUP / part
    folder.mkdir(exist_ok=False)
    strategy, token = policy(root)
    teacher, order, raw, batch, predicted, scores = prepare(root, part)
    ranks = ranking(scores[strategy])
    n = len(raw)
    save_json(
        folder / "requests.json",
        {
            "ordering": order,
            "selection": token,
            "rank": ranks.tolist(),
            "policy": strategy,
            "uncertainty": scores[strategy].tolist(),
        },
    )
    # Freeze every plan before requesting any small images. Only the
    # selected subset is passed to the vector solver. Revisions start from
    # the same 512-only trace for every budget, including the fixed control.
    plans = {
        f"q{round(100 * b):03d}": schedule(ranks, round(n * b))
        for b in (0.0, *LEVELS, 4.0)
    }
    plans["fixed24"] = {s: np.arange(n if s == 24 else 0) for s in QUERY}
    scores = {}
    for key, req in plans.items():
        selected = readings(raw, req, acquire(teacher, req))
        out, changed = (
            revise(batch, predicted, selected) if key != "q000" else (batch, [])
        )
        store(folder, key, out)
        audit, obs = report(teacher, out, req)
        obs["updates"] = len(changed)
        scores[key] = obs
        audit.update(
            ordering=order,
            selection=token,
            updated=changed,
            request={str(k): v.tolist() for k, v in req.items()},
        )
        save_json(folder / f"{key}.json", audit)
        save_json(
            folder / "summary.json",
            {"ordering": order, "selection": token, "results": scores},
        )
        print(
            part,
            key,
            obs["five"],
            obs["observed"],
            len(changed),
            obs["requests"],
            obs["misses"],
            round(monotonic() - start, 1),
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=("select", "independent", "gj"))
    a = p.parse_args()
    torch.set_num_threads(1)
    if a.part == "select":
        calibrate(a.root)
    else:
        run(a.root, a.part)
