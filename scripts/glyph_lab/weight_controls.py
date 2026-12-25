"""Re-render shortlisted width candidates with four styles and two engines.

The conservative subset has no measured change in connected regions.
Counter repairs with independent local support have a separate, stricter
review path. Both lists require the three original renderer reports.
"""

import argparse
import gzip
import json
import tempfile
from collections import Counter
from pathlib import Path
from time import monotonic

from catalogue_pool import SCALES, VIEW, decide, inspect
from catalogue_quality import FACES, LINKS, TYPES
from comparison import read
from metrics import save_json
from prepare import digest
from scale_data import INTERMEDIATE
from terminal_data import source
from weight_panel import primary
from weight_rank import decisions
from weight_trials import GROUP, delta, replace

BLOCK = 176


def assembly(root):
    _, lines, _, _ = source(root, "gj")
    scores, cut = decisions(root)
    selected = []
    for r in primary(root):
        if not r["tests"]["eligible"]:
            continue
        gid, j = r["master"], r["pen"]
        name = r["id"]
        score = scores[name, j]
        old = lines[gid]
        new = replace(old, j)
        key = old.split("$")[j]
        v = new.split("$")[j]
        selected.append(
            {
                "id": name,
                "kind": "width",
                "master": gid,
                "pen": j,
                "approved": False,
                "original": old,
                "candidate": new,
                "prior": [key],
                "new": v,
                "faces": r["faces"],
                "stable": r["tests"]["invariant"],
                "qualified": score >= cut,
                "score": score,
                "cursive": False,
                "variation": r["change"],
                "group": "unreviewed",
            }
        )
    return selected


def input_spec(root):
    return {
        "sizing": digest(root / GROUP / "primary.json"),
        "ranking": digest(root / GROUP / "rank.json"),
        "sizes": list(SCALES),
        "web": list(VIEW),
        "batch": BLOCK,
        "regions": 1,
    }


def review(item):
    target = item["independent"]
    # Transfer results are stored in the same format as the other KAGE
    # experiments. They are rebuilt from the complete fonts before review.
    item["transfer"] = {}
    for tag, result in target.items():
        if tag.startswith("chrome_"):
            continue
        item["transfer"][tag] = {
            "changed": [s for s in INTERMEDIATE if s in result["different"]],
            "clipped": [s for s in INTERMEDIATE if s in result["overflow"]],
            "lost": [s for s in INTERMEDIATE if s in result["lost"]],
            "deltas": [
                result["deltas"][str(s)]
                for s in INTERMEDIATE
                if str(s) in result["deltas"]
            ],
        }
    item["gates"] = decide(item)
    gates = item["gates"]
    # Score structural corrections separately: the conservative screen
    # explicitly excludes any change to an independent island or counter.
    clean = gates["all"] and gates["identity"] and gates["transfer"]
    supported = clean and all(not row["unsupported"] for row in target.values())
    correction = any(
        delta({"change": item["variation"]}, k, TYPES + LINKS) < 0 for k in FACES
    ) or any(s["restored"] for s in target.values())
    item["evidence"] = {
        "no_new_defects": clean,
        "supported": supported,
        "recovery": correction,
        "reserve": clean and gates["invariant"] and not gates["retained"],
        "review": supported
        and correction
        and item["qualified"]
        and not gates["invariant"],
    }


def checkpoint(root, folder, key, j, chunk, build):
    path = folder / f"{j:05d}.gz"
    stamp = path.with_suffix(".json")
    if build and not stamp.exists():
        with tempfile.TemporaryDirectory(dir=folder) as t:
            inspect(root, chunk, Path(t), regional=True)
        for item in chunk:
            review(item)
        temp = path.with_suffix(".tmp")
        with gzip.open(temp, "wt", compresslevel=2) as file:
            json.dump(chunk, file, allow_nan=False)
        temp.replace(path)
        save_json(stamp, {"config": key, "start": j, "hash": digest(path)})
    if read(stamp) != {"config": key, "start": j, "hash": digest(path)}:
        raise ValueError("stale width control shard")
    with gzip.open(path, "rt") as file:
        records = json.load(file)
    for a, b in zip(chunk, records, strict=True):
        if any(b[k] != v for k, v in a.items()) or decide(b) != b["gates"]:
            raise ValueError("changed width proposal")
        previous = b["evidence"]
        review(b)
        if previous != b["evidence"]:
            raise ValueError("changed recovery criteria")
    return records


def read_all(root, *, create=False):
    start = monotonic()
    items = assembly(root)
    folder = root / GROUP / "controls"
    folder.mkdir(exist_ok=True, parents=True)
    key = input_spec(root)
    result = []
    ids = set()
    totals = Counter()
    for i in range(0, len(items), BLOCK):
        chunk = items[i : i + BLOCK]
        rows = checkpoint(root, folder, key, i, chunk, create)
        for r in rows:
            totals.update(k for k, ok in {**r["gates"], **r["evidence"]}.items() if ok)
            if r["gates"]["retained"]:
                ids.add(r["id"])
        result.extend(rows)
        if create:
            print(
                len(result),
                len(items),
                len(ids),
                dict(totals),
                round(monotonic() - start, 1),
                flush=True,
            )
    spec = {
        "config": key,
        "outcomes": dict(totals),
        "evaluated": len(items),
        "conservative": len(ids),
    }
    if create:
        save_json(folder / "audit.json", spec)
    if read(folder / "audit.json") != spec:
        raise ValueError("unexpected width candidate count")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    read_all(p.parse_args().root, create=True)
