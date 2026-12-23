"""Run a measurement-only correction on the frozen adaptive trials.

The original positions and the acquisition plan are shared with the
no-retry study. Never use a report of failures to select a glyph to retry.
"""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

import numpy as np
from adaptive import ranking
from adaptive_study import acquire
from comparison import read
from fusion_study import readings, schedule, store
from large_input import QUERY, SIDE
from metrics import save_json
from peer_request import GROUP as PARENT
from peer_request import LEVELS
from peer_request import policy as first
from peer_request_study import report
from peer_retry import GROUP, correct, policy
from prepare import digest
from scale_data import teach
from transfer_study import cohort


def schedules(order):
    n = order.shape[0]
    policy = {
        f"q{round(b * 100):03d}": schedule(order, round(n * b))
        for b in (0.0, *LEVELS, 4.0)
    }
    policy["fixed24"] = {s: np.arange(n if s == 24 else 0) for s in QUERY}
    return policy


def source(root, part):
    teacher, order = cohort(root, part)
    folder = root / PARENT / part
    record = read(folder / "requests.json")
    if record["ordering"] != order or (record["policy"], record["selection"]) != first(
        root
    ):
        raise ValueError("unrecognized ranking")
    rank = ranking(np.asarray(record["uncertainty"]))
    if record["rank"] != rank.tolist() or len(rank) != len(teacher.ids):
        raise ValueError("changed request order")
    return teacher, order, schedules(rank)


def run(root, part, only=None):
    start = monotonic()
    token = policy(root)
    parent = root / PARENT / part
    dest = root / GROUP / part
    dest.mkdir(exist_ok=True)
    teacher, order, plans = source(root, part)
    raw = teach(teacher, SIDE)
    results = {}
    for key, req in plans.items():
        if only and key not in only:
            continue
        trace = parent / f"{key}.json.gz"
        path = dest / f"{key}.json"
        vector = dest / f"{key}.json.gz"
        font = dest / f"{key}.otf"
        info = {
            "source": digest(trace),
            "ordering": order,
            "plan": digest(parent / "requests.json"),
            "selection": token,
            "positions": {str(s): v.tolist() for s, v in req.items()},
        }
        if not path.exists():
            with gzip.open(trace, "rt") as f:
                batch = json.load(f)
            observed = readings(raw, req, acquire(teacher, req))
            updated, changes, failed = correct(batch, observed)
            store(dest, key, updated)
            audit, stats = report(teacher, updated, req, font=font)
            if any(
                k != v
                for k, v in zip(
                    stats["unresolved"], [teacher.ids[i] for i in failed], strict=True
                )
            ):
                raise ValueError("unexpected render change after CFF reload")
            stats["recovered"] = len(changes)
            audit.update(
                config=info,
                corrected=changes,
                stats=stats,
                paths=digest(vector),
                font=digest(font),
            )
            save_json(path, audit)
        audit = read(path)
        if (
            audit["config"] != info
            or audit["paths"] != digest(vector)
            or audit["font"] != digest(font)
        ):
            raise ValueError("stale repair experiment")
        result = results[key] = audit["stats"]
        print(
            part,
            key,
            result["five"],
            result["observed"],
            result["recovered"],
            result["misses"],
            result["lost"],
            result["unresolved"][:4],
            round(monotonic() - start, 2),
            flush=True,
        )
        if not only:
            save_json(
                dest / "summary.json",
                {"ordering": order, "selection": token, "results": results},
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=("gj", "independent"))
    p.add_argument("--only", nargs="+")
    a = p.parse_args()
    run(a.root, a.part, a.only)
