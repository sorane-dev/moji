"""Find jointly safe combinations on the 291 Mincho counter discrepancies.

A learned stroke score orders reversible width changes. Keep separate lanes
for high confidence combinations and for actions with observed local repairs
but low model confidence. Search never replaces a pen class or endpoint.
"""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from time import monotonic

from catalogue_quality import LINKS, TYPES, baseline, differences, execute
from comparison import read
from metrics import save_json
from prepare import digest
from weight_rank import decisions
from weight_trials import GROUP as SOURCE
from weight_trials import delta, passing, records, replace

GROUP = "width-sets"
BLOCK = 1000
MAXIMUM = 3
BEAM = 5
CAP = 14


def settings(root):
    return {
        "baseline": digest(root / "catalogue/baseline/identity.json"),
        "rank": digest(root / SOURCE / "rank.json"),
        "single": digest(root / SOURCE / "trials/manifest.json"),
        "depth": MAXIMUM,
        "beam": BEAM,
        "per_glyph": CAP,
        "version": 1,
    }


def modify(program, pens):
    if list(pens) != sorted(set(pens)) or not pens or pens[0] < 0:
        raise ValueError("invalid width combination")
    for k in pens:
        program = replace(program, k)
    return program


def grade(row):
    c = row["change"]
    topology = tuple(-delta(row, f, TYPES) for f in ("mincho", "legacy", "gothic"))
    links = tuple(-delta(row, f, LINKS) for f in ("mincho", "legacy", "gothic"))
    # Hold a lane for near-misses to allow a second change to compensate a
    # small overlap loss, while retaining every structural test at the end.
    return (
        all(v["safe"] for v in c.values()),
        *topology,
        passing(row),
        *links,
        row["qualified"],
        min(c[f]["iou"] for f in ("mincho", "legacy")),
        row["score"],
    )


def candidates(items):
    picked = {}
    for order in (
        grade,
        lambda r: (r["score"], grade(r)),
        lambda r: (r["qualified"], grade(r)),
    ):
        for r in sorted(items, key=order, reverse=True)[:BEAM]:
            picked.setdefault(tuple(r["pens"]), r)
    return list(picked.values())[:CAP]


def combine(initial, frontier, depth):
    first = candidates(initial)
    if depth == 2:
        return sorted(
            {
                tuple(sorted([a["pens"][0], b["pens"][0]]))
                for a, b in combinations(first, 2)
            }
        )
    return sorted(
        {
            tuple(sorted(p["pens"] + q["pens"]))
            for p in candidates(frontier)
            for q in first
            if q["pens"][0] not in p["pens"]
        }
    )


def trial(root):
    start = monotonic()
    dest = root / GROUP
    dest.mkdir(exist_ok=True)
    rows = {
        r["id"]: r
        for r in baseline(root)["rows"]
        if sum(r["mincho"]["topology"].values())
    }
    scores, cut = decisions(root)
    original = defaultdict(list)
    for r in records(root):
        name = r["id"]
        if name in rows:
            k = r.pop("pen")
            prob = scores[name, k]
            r.update(score=prob, qualified=prob >= cut, pens=[k])
            original[name].append(r)
    print("irregular", len(rows), "editable", len(original), flush=True)
    spec = settings(root)
    frontier = original
    seen = []
    for depth in range(2, MAXIMUM + 1):
        keys = [
            (name, pens)
            for name in original
            for pens in combine(original[name], frontier[name], depth)
        ]
        stage = defaultdict(list)
        stats = Counter()
        for j in range(0, len(keys), BLOCK):
            subset = keys[j : j + BLOCK]
            path = dest / f"{depth}-{j:06d}.gz"
            stamp = path.with_suffix(".json")
            if not stamp.exists():
                lines = [
                    (name, modify(rows[name]["program"], ids)) for name, ids in subset
                ]
                report = execute(lines)
                trials = []
                for (name, ids), row in zip(subset, report["rows"], strict=True):
                    prob = min(scores[name, k] for k in ids)
                    trials.append(
                        {
                            "id": name,
                            "score": prob,
                            "qualified": prob >= cut,
                            "pens": list(ids),
                            "change": differences(rows[name], row),
                        }
                    )
                with gzip.open(path, "wt", compresslevel=2) as f:
                    json.dump(trials, f, allow_nan=False)
                save_json(
                    stamp,
                    {
                        "settings": spec,
                        "file": digest(path),
                        "depth": depth,
                        "offset": j,
                    },
                )
            if read(stamp) != {
                "settings": spec,
                "file": digest(path),
                "depth": depth,
                "offset": j,
            }:
                raise ValueError("changed combined search")
            seen.append([path.name, digest(path)])
            with gzip.open(path, "rt") as f:
                trials = json.load(f)
            if [(r["id"], tuple(r["pens"])) for r in trials] != subset:
                raise ValueError("wrong combination")
            for r in trials:
                stage[r["id"]].append(r)
                if passing(r):
                    stats["safe"] += 1
                    stats["qualified"] += int(r["qualified"])
                    if delta(r, "mincho", TYPES) < 0:
                        stats["restored"] += 1
                        stats["ranked_recovery"] += int(r["qualified"])
            if not j % (4 * BLOCK) or j + len(subset) == len(keys):
                print(
                    depth,
                    j + len(subset),
                    len(keys),
                    dict(stats),
                    round(monotonic() - start, 1),
                    flush=True,
                )
        frontier = stage
    save_json(
        dest / "search.json",
        {
            "settings": spec,
            "files": seen,
            "affected": len(rows),
            "searched": len(original),
        },
    )


def results(root):
    folder = root / GROUP
    doc = read(folder / "search.json")
    if doc["settings"] != settings(root):
        raise ValueError("unexpected composite results")
    for filename, checksum in doc["files"]:
        path = folder / filename
        if digest(path) != checksum:
            raise ValueError("changed composite result")
        with gzip.open(path, "rt") as f:
            yield from json.load(f)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    trial(parser.parse_args().root)
