"""Carry multiple alternatives per ID through independent family validation.

The first visual sheet picks one length proposal per glyph. A safe runner-up
or a true change in connectivity would otherwise be discarded too early.
Also test whether a high-confidence insertion continues an existing stroke,
and whether jointly scored width edits improve anomalies left by one edit.
"""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from time import monotonic

from catalogue_pool import SCALES, VIEW, assess_family
from catalogue_quality import TYPES, baseline, config
from comparison import read
from extent_data import geometry, replace
from metrics import save_json
from pen_data import parse
from prepare import digest
from terminal_data import source
from weight_controls import BLOCK, checkpoint
from weight_panel import classify, evaluate
from weight_trials import delta, passing, toggle
from width_sets import GROUP as MIX
from width_sets import modify, results

LENGTH = "length-pool"
TARGETS = (LENGTH, MIX)
EDGES = "extent/paired-variants/safeguards.json"
INSERTIONS = "pen/proof/proposals.json"
OFFSETS = (0.0, -2.0, -1.0, 1.0, 2.0)
LIMIT = 9.0


def settings(root, kind):
    sources = (EDGES, INSERTIONS) if kind == LENGTH else (f"{MIX}/search.json",)
    return {
        "files": {k: digest(root / k) for k in sources},
        "cohort": config(),
        "sizes": list(SCALES),
        "view": list(VIEW),
        "offsets": list(OFFSETS),
        "limit": LIMIT,
        "rule": 1,
        "batch": BLOCK,
    }


def extensions(record):
    """Only axial continuation of a predicted missing stroke is allowed."""
    item = parse(record["new"])
    if not item or not item[0][-1]:
        return
    axis = item[0][-1] - 1
    segment = item[1]
    h = float(segment[0, 1 - axis])
    lo, hi = sorted(map(float, segment[[0, -1], axis]))
    original = record["original"]
    pens = original.split("$")
    for j, pen in enumerate(pens):
        loc = geometry(pen)
        if loc is None or axis != loc[0] or abs(loc[1] - h) > 1.9:
            continue
        left, right = loc[2:]
        for d, (distance, value) in enumerate(
            ((abs(left - hi), lo), (abs(right - lo), hi))
        ):
            if distance > LIMIT or (value - (left, right)[d]) * (2 * d - 1) < 5:
                continue
            for offset in OFFSETS:
                v = round(value + offset, 1)
                if not 0 <= v <= 200:
                    continue
                line = replace(original, j, d, v)
                tokens = line.split("$")
                # The short stroke may be light or regular. Try both
                # reversible variants without changing the other pens.
                for k in range(2):
                    if k:
                        tokens[j] = toggle(tokens[j])
                        if not tokens[j]:
                            continue
                    yield {
                        "id": record["id"],
                        "master": record["master"],
                        "original": original,
                        "pen": j,
                        "candidate": "$".join(tokens),
                        "kind": "continuation",
                        "prior": [pen],
                        "new": tokens[j],
                        "score": record["score"],
                        "qualified": True,
                        "cursive": False,
                        "approved": False,
                        "group": "unreviewed",
                        "proposal": record["new"],
                    }


def lengths(root):
    pool = {}
    for item in read(root / EDGES)["rows"]:
        if item["primary"] and item["strong"] and not item["cursive"]:
            r = {
                k: item[k]
                for k in (
                    "id",
                    "master",
                    "original",
                    "candidate",
                    "pen",
                    "prior",
                    "new",
                    "score",
                    "faces",
                )
            }
            r.update(
                kind="extent",
                qualified=True,
                cursive=False,
                approved=False,
                group="unreviewed",
            )
            pool[(r["id"], r["candidate"])] = r
    for record in read(root / INSERTIONS)["items"]:
        if record["strong"] and not record["cursive"]:
            for r in extensions(record):
                pool.setdefault((r["id"], r["candidate"]), r)
    records = list(pool.values())
    assess_family(records, baseline(root), None)
    return records


def combinations(root, lines):
    ids = {r["id"]: i for i, r in enumerate(lines[0])}
    for proposal in results(root):
        if not passing(proposal):
            continue
        name = proposal["id"]
        i = ids[name]
        old = lines[1][i]
        pens = proposal["pens"]
        new = modify(old, pens)
        if modify(new, pens) != old or lines[0][i]["cursive"]:
            raise ValueError("unexpected width combination")
        yield {
            "id": name,
            "master": i,
            "original": old,
            "candidate": new,
            "pens": pens,
            "kind": "widths",
            "prior": [old.split("$")[j] for j in pens],
            "new": " ／ ".join(new.split("$")[j] for j in pens),
            "score": proposal["score"],
            "qualified": proposal["qualified"],
            "cursive": False,
            "approved": False,
            "group": "unreviewed",
            "variation": proposal["change"],
        }


def run_primary(root, kind):
    start = monotonic()
    rows, lines, deps, ref = source(root, "gj")
    directory = root / kind
    directory.mkdir(exist_ok=True)
    key = settings(root, kind)
    records = (
        lengths(root) if kind == LENGTH else list(combinations(root, (rows, lines)))
    )
    examples = []
    for item in records:
        j = item["master"]
        if (
            lines[j] != item["original"]
            or rows[j]["id"] != item["id"]
            or rows[j]["cursive"]
        ):
            raise ValueError("wrong alternative ID")
        change = {"change": item["variation"]}
        item["counter_gain"] = delta(change, "mincho", TYPES) < 0
        item["family"] = passing(change)
        if (item["family"] or item["kind"] == "continuation") and "faces" not in item:
            examples.append(item)
    print("search", kind, len(records), "primary", len(examples), flush=True)
    for j in range(0, len(examples), BLOCK):
        part = examples[j : j + BLOCK]
        evaluate(part, rows, lines, deps, ref, custom=True)
        if not j % (4 * BLOCK) or j + len(part) == len(examples):
            print(
                kind,
                j + len(part),
                len(examples),
                round(monotonic() - start, 2),
                flush=True,
            )
    stats = Counter()
    for r in records:
        tests = classify(r) if "faces" in r else None
        r["stable"] = bool(tests and tests["invariant"])
        r["eligible"] = bool(tests and tests["eligible"] and r["family"])
        if r["family"]:
            stats["family"] += 1
        if r["eligible"]:
            stats.update(
                {
                    "eligible": 1,
                    "ranked": int(r["qualified"]),
                    "counter": int(r["counter_gain"]),
                }
            )
    file = directory / "additional.gz"
    with gzip.open(file, "wt", compresslevel=2) as f:
        json.dump(records, f, allow_nan=False)
    save_json(
        file.with_suffix(".json"),
        {
            "config": key,
            "programs": len(records),
            "outcomes": dict(stats),
            "data": digest(file),
        },
    )
    print(kind, dict(stats), round(monotonic() - start, 2), flush=True)


def tested(root, kind):
    file = root / kind / "additional.gz"
    state = read(file.with_suffix(".json"))
    if state["config"] != settings(root, kind) or state["data"] != digest(file):
        raise ValueError("stale alternative pool")
    with gzip.open(file, "rt") as f:
        data = json.load(f)
    if len(data) != state["programs"]:
        raise ValueError("wrong candidate count")
    return data


def all_checks(root, kind, *, create=False):
    started = monotonic()
    folder = root / kind / "controls"
    folder.mkdir(exist_ok=True)
    items = [r for r in tested(root, kind) if r["eligible"]]
    results = []
    totals = Counter()
    key = {
        "source": digest(folder.parent / "additional.json"),
        "checks": settings(root, kind),
    }
    for i in range(0, len(items), BLOCK):
        group = checkpoint(root, folder, key, i, items[i : i + BLOCK], create)
        for x in group:
            totals.update(k for k, ok in {**x["gates"], **x["evidence"]}.items() if ok)
        results.extend(group)
        if create:
            print(
                kind,
                len(results),
                len(items),
                dict(totals),
                round(monotonic() - started, 2),
                flush=True,
            )
    doc = {"inputs": key, "n": len(items), "outcomes": dict(totals)}
    path = folder / "audit.json"
    if create:
        save_json(path, doc)
    if read(path) != doc:
        raise ValueError("stale additional control")
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("task", choices=TARGETS)
    p.add_argument("--only", choices=("primary", "controls"))
    a = p.parse_args()
    if a.only != "controls":
        run_primary(a.root, a.task)
    if a.only != "primary":
        all_checks(a.root, a.task, create=True)
