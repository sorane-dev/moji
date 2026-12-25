"""Measure one KAGE stroke-width modifier at a time in three presets.

The temporary programs leave the coordinates, end types, names and all
dependencies untouched. Keep all counterexamples. No modified glyph is
promoted into the catalogue, even if all three quality reports improve.
"""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from time import monotonic

from catalogue_quality import (
    FACES,
    LINKS,
    TYPES,
    baseline,
    config,
    differences,
    execute,
)
from comparison import read
from metrics import save_json
from prepare import RECORDED, VISUAL, digest

GROUP = "stroke-weight"
BLOCK = 1000
TAGS = (1, 2, 3, 4, 6, 7)


def toggle(pen):
    tag, sep, data = pen.partition(":")
    t = int(tag)
    if not sep or t % 100 not in TAGS or not 0 < t < 200:
        return None
    return str(t - 100 if t >= 100 else t + 100) + ":" + data


def replace(line, k):
    pens = line.split("$")
    new = toggle(pens[k])
    if new is None:
        raise ValueError("unavailable weight change")
    pens[k] = new
    return "$".join(pens)


def prior(row):
    return int(any(row["mincho"]["topology"][f] for f in TYPES))


def options(doc):
    known = sorted(doc["rows"], key=prior, reverse=True)
    for row in known:
        if int(row["id"][2:]) in RECORDED | VISUAL:
            continue
        for k, p in enumerate(row["program"].split("$")):
            if toggle(p) is not None:
                yield row["id"], k


def spec():
    return {"identity": config(), "tags": list(TAGS), "block": BLOCK, "version": 1}


def check(folder, start, info, keys):
    f = folder / f"{start:06d}.gz"
    if read(f.with_suffix(".json")) != {
        "config": info,
        "data": digest(f),
        "start": start,
    }:
        raise ValueError("invalid modifier cache")
    with gzip.open(f, "rt") as handle:
        records = json.load(handle)
    if [(v["id"], v["pen"]) for v in records] != keys:
        raise ValueError("unaligned width measurements")
    return records


def delta(r, key, group):
    return sum(r["change"][key][k] for k in group)


def passing(r, *, strict=True):
    d = r["change"]
    v = d["legacy"]
    return (
        all(d[k]["safe"] for k in FACES)
        and v["before"] == v["after"] == "HighConfidence"
        and d["mincho"]["iou"] > 0
        and (not strict or v["iou"] > 0)
    )


def relevant(row):
    return any(delta(row, k, TYPES + LINKS) < 0 for k in FACES)


def measure(root, limit=None):
    start = monotonic()
    doc = baseline(root)
    rows = {r["id"]: r for r in doc["rows"]}
    folder = root / GROUP / "trials"
    folder.mkdir(parents=True, exist_ok=True)
    info = spec()
    items = list(options(doc))
    seen = []
    summary = Counter()
    names = set()
    print(len(items), "candidates", flush=True)
    for j in range(0, len(items), BLOCK):
        if limit and j >= limit:
            return
        keys = items[j : j + BLOCK]
        f = folder / f"{j:06d}.gz"
        if f.with_suffix(".json").exists():
            current = check(folder, j, info, keys)
        else:
            edited = [(name, replace(rows[name]["program"], p)) for name, p in keys]
            result = execute(edited)
            current = [
                {"id": name, "pen": k, "change": differences(rows[name], row)}
                for (name, k), row in zip(keys, result["rows"], strict=True)
            ]
            tmp = f.with_suffix(".tmp")
            with gzip.open(tmp, "wt", compresslevel=2) as h:
                json.dump(current, h, allow_nan=False)
            tmp.replace(f)
            save_json(
                f.with_suffix(".json"), {"config": info, "data": digest(f), "start": j}
            )
        for r in current:
            if not passing(r, strict=False):
                continue
            summary["structural"] += 1
            if not passing(r):
                continue
            summary["strict"] += 1
            summary["connections"] += int(relevant(r))
            if delta(r, "mincho", TYPES) < 0:
                summary["counter"] += 1
                names.add(r["id"])
        seen.append(digest(f))
        print(
            j + len(current),
            dict(summary),
            len(names),
            round(monotonic() - start, 1),
            flush=True,
        )
    save_json(
        folder / "manifest.json",
        {
            "config": info,
            "files": seen,
            "counts": dict(summary),
            "trials": len(items),
            "with_topology_gain": len(names),
        },
    )


def records(root):
    folder = root / GROUP / "trials"
    rows = baseline(root)
    keys = list(options(rows))
    info = spec()
    manifest = read(folder / "manifest.json")
    if manifest["config"] != info or manifest["trials"] != len(keys):
        raise ValueError("changed width search")
    for j, token in zip(range(0, len(keys), BLOCK), manifest["files"], strict=True):
        if digest(folder / f"{j:06d}.gz") != token:
            raise ValueError("changed measurements")
        yield from check(folder, j, info, keys[j : j + BLOCK])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    measure(a.root, a.limit)
