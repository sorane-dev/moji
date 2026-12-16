#!/usr/bin/env python3
"""Prioritize one-stroke trials for humans, never update an approval or catalog.

Reading the compact checked-in evidence and making a Studio comparison only
require the standard library. To remeasure actual files use trial_prints.py,
trial_summary.py and trial_browser.py. Hashes detect stale or mixed runs. They
do not authenticate a reviewer's identity or grant publication rights.
"""

import argparse
from collections import Counter
from pathlib import Path

from definition_draft import dependencies, one, studio
from finish_plan import read, require, save
from trial_catalog import CAT, FACES, HANDS, PATCHES, edited, grouping, hashfile

DEFAULT = Path("docs/trial-catalog")
ENGINES = ("chromium", "firefox", "webkit")


def loss(events):
    # Count a display once even if several levels reported the problem.
    # Gains in other places, sizes or levels cannot cancel a loss.
    affected = set()
    for setting, size, t, kind, index, change in events:
        require(
            9 <= size <= 18
            and 0 < t < 256
            and kind in ("white", "ink")
            and change in ("lost", "gained")
            and index > 0,
            "invalid event",
        )
        if change == "lost":
            affected.add((setting, size))
    return len(affected)


def reading(row, outputs):
    require(set(row["hands"]) == set(HANDS), "missing face")
    ft = [
        [hand + "/" + mode, *e]
        for hand, v in row["hands"].items()
        for mode, *e in v["events"]
    ]
    summary = row["judgement"]
    events = Counter(change + "_" + k for _, _, _, k, _, change in ft)
    require(
        all(
            events[q + "_" + kind] == summary[q + "_" + kind]
            for q in ("lost", "gained")
            for kind in ("white", "ink")
        ),
        "inconsistent event count",
    )
    sizes = {"ft": loss(ft), **{k: loss(v["changes"]) for k, v in outputs.items()}}
    flags = []
    if not summary["matched"] or any(h["missing"] for h in row["hands"].values()):
        flags.append("unconfirmed")
    if summary["newWarnings"] or any(h["warnings"] for h in row["hands"].values()):
        flags.append("large")
    if any(summary["nonIncreasing"].values()):
        flags.append("weight")
    if any(sizes.values()):
        flags.append("small")
    return {"id": row["id"], "flags": flags, "loss": sizes}


def evidence(folder, catalog=CAT, patches=PATCHES):
    ledger = folder / "trials.json"
    edits = folder / "one-stroke.json"
    table = folder / "table.json"
    index = read(ledger)
    changes = read(edits)
    proof = read(table)
    require(
        changes["schema"] == proof["schema"] == 1
        and changes["review_only"] is True
        and proof["review_only"] is True
        and hashfile(catalog) == changes["catalog"] == index["catalog"]
        and hashfile(patches) == index["overlay"]
        and hashfile(edits) == proof["edits"] == index["edits"]
        and hashfile(ledger) == proof["inputs"]["trials"],
        "mismatched catalog, overlays or measurements",
    )
    records = {item["change"]["id"]: item for item in changes["cases"]}
    public = {v["kage_name"] for v in read(patches)["patches"]}
    assigned = {}
    for tag, (group, batch) in enumerate(
        zip(grouping(changes["cases"]), index["batches"], strict=True), 1
    ):
        require(
            public.isdisjoint(group)
            and batch["ids"] == [v["id"] for v in group.values()],
            "different trial groups",
        )
        assigned.update(dict.fromkeys(batch["ids"], tag))
    require(
        len(proof["cases"]) == len(records)
        and {r["id"]: r["batch"] for r in proof["cases"]} == assigned,
        "incomplete proof",
    )
    faces = {h + "/" + k for h in HANDS for k in FACES}
    require(set(proof["prints"]) == faces, "incomplete builds")
    browsers = {}
    for engine in ENGINES:
        run = read(folder / (engine + ".json"))
        require(
            run["review_only"] is True
            and run["table"] == hashfile(table)
            and run["engine"] == engine
            and run["cases"].keys() == records.keys()
            and set(run["controls"]) == faces,
            "unrelated browser data",
        )
        for control in run["controls"].values():
            require(
                len(control) == len(index["batches"]) + 1
                and all(0.85 < t["check"] <= 1 for t in control),
                "missing control",
            )
        browsers[engine] = run
    return records, proof, browsers


def priority(proof, browsers):
    for row in proof["cases"]:
        outputs = {k: o["cases"][row["id"]] for k, o in browsers.items()}
        yield reading(row, outputs)


def draft(catalog, case, review, table):
    c = case["change"]
    pack = read(catalog)
    item = one(i for i in pack["items"] if i["figure_name"] == c["figure"])
    require(c["id"] == review["id"], "proposal does not match review")
    raw = edited(item, c)
    styles = {h for h, _ in case["stable"]}
    require(styles.intersection({"regular", "gothic"}), "no relevant regular face")
    payload = {
        "v": 1,
        "id": "proof-" + c["figure"] + "-" + c["candidate"][:10],
        "ref_name": c["figure"],
        "style": "mincho" if "regular" in styles else "gothic",
        "cp": c["cp"],
        "font_source": "acgjm",
        "kage": raw,
        "deps": dependencies(raw, pack["dependencies"]),
    }
    return {
        "kind": "unapproved-kage-proof",
        "review_only": True,
        "review": review,
        "source": hashfile(catalog),
        "table": hashfile(table),
        "before": item["kage"],
        "edit": c,
        "studio": payload,
        "url": studio(payload),
    }


def run(a):
    items, table, web = evidence(a.input, a.catalog, a.patches)
    ordered = sorted(priority(table, web), key=lambda q: (bool(q["flags"]), q["id"]))
    print("Draft             FT Chrome Firefox WebKit | flags (no automatic approvals)")
    for r in ordered:
        values = "".join(
            str(n).rjust(w)
            for n, w in zip(r["loss"].values(), (3, 7, 8, 7), strict=True)
        )
        print(r["id"][:17], values, "|", ",".join(r["flags"]) or "inspect first")
    if a.draft is not None or a.out is not None:
        require(
            a.draft and a.out and not a.out.exists(), "specify --draft and a new --out"
        )
        entry = one(v for v in ordered if v["id"].startswith(a.draft))
        save(a.out, draft(a.catalog, items[entry["id"]], entry, a.input / "table.json"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catalog", type=Path, default=CAT)
    p.add_argument("--patches", type=Path, default=PATCHES)
    p.add_argument("--input", type=Path, default=DEFAULT)
    p.add_argument("--draft")
    p.add_argument("--out", type=Path)
    run(p.parse_args())
