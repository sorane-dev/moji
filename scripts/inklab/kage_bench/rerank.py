"""Prefer candidates supported by vectors before independent font checks.

No test image, measured FreeType flag or manual choice enters this queue.
Keep the existing native acceptance result separate from the review queue.
"""

from argparse import ArgumentParser
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
from hashlib import sha256
import json

import numpy as np

from .choose import control, evaluate
from .clearance import get_contours, analysis
from .probe import LAB, CATALOG, DEFAULT
from .propose import replace
from .signals import Cases, single


def passed(a, b):
    return a["buffered"] and b["buffered"] and a["wide"] == b["wide"] and a["fixed"] == b["fixed"]


def candidates(folder, db):
    with (folder / "runs.jsonl").open() as src:
        for trial, data in zip(single(folder / "input.json"), src, strict=True):
            record = json.loads(data)
            v = np.array(record["values"])
            control(trial, record, v, db)
            base = evaluate(trial, record, v, db, retain=True)
            yield trial, record, v, base


def coarse_trial(args):
    item, line = args
    return analysis(item, json.loads(line), detail=False)


def run(o):
    src = LAB / "proposals" / o.source
    dest = LAB / "proposals" / o.output
    if src == dest:
        raise ValueError("preserve first pass")
    dest.mkdir(exist_ok=True)
    db = Cases()
    catalog = single(o.repo / CATALOG)
    glyphs = {e["figure_name"]: e for e in catalog["items"]}
    rows = []
    keys = []
    for t, r, v, draft in candidates(src, db):
        orig = glyphs[t["gj"]]["kage"]
        assert sha256(orig.encode()).hexdigest() == t["before"]
        keys.append(t["gj"])
        for i in draft["order"]:
            rows.append(evaluate(t, r, v, db, select=i))
    print(len(keys), "letters", len(rows), "shortlist", flush=True)
    if not rows:
        raise ValueError("no candidates")
    file = get_contours(rows, o.repo, dest, 0.003, "test")
    todo = []
    info = {}
    with Pool(o.jobs) as workers, file.open() as stream:
        sequence = zip(rows, stream, strict=True)
        for j, record in enumerate(workers.imap(coarse_trial, sequence, chunksize=6)):
            item = rows[j]
            info[item["gj"], item["selected"]] = record
            if record["buffered"]:
                todo.append(item)
            if j % 100 == 0:
                print(j, len(todo), flush=True)
    # Recut curves at 6x finer tolerance and require the same transitions.
    path = get_contours(todo, o.repo, dest, 0.0005, "verify")
    decisions = {}
    for item, line in zip(todo, path.open(), strict=True):
        gj = item["gj"]
        coarse = info[gj, item["selected"]]
        precise = analysis(item, json.loads(line))
        if passed(coarse, precise) and gj not in decisions:
            decisions[gj] = (item, precise)
            glyphs[gj]["kage"] = replace(glyphs[gj]["kage"], item["edit"])
    picked = []
    verified = {}
    order = single(src / "chosen.json")
    first = {q["gj"]: q["selected"] for q in order}
    assert keys == list(first)
    counters = Counter()
    for key in keys:
        if key not in decisions:
            continue
        item, record = decisions[key]
        item["wasFirst"] = item["selected"] == first[key]
        picked.append(item)
        verified[key] = record
        counters["selected"] += 1
        counters["first"] += int(item["wasFirst"])
        counters["native"] += int(item["judge"]["accept"])
        counters[item["group"]] += 1

    def dump(name, value):
        (dest / name).write_text(
            json.dumps(value, separators=(",", ":"), ensure_ascii=False) + "\n"
        )

    dump("shadow.json", catalog)
    dump("chosen.json", picked)
    dump(
        "tested.json",
        [
            dict(
                gj=k[0],
                choice=k[1],
                **{p: r[p] for p in ["vector", "buffered", "risk", "sensitive", "fixed", "wide"]},
            )
            for k, r in info.items()
        ],
    )
    dump("verified.json", verified)
    print(counters)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("output")
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--jobs", type=int, default=2)
    run(p.parse_args())
