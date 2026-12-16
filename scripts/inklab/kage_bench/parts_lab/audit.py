"""Compare stroke-only edits to part-informed repairs on the exact same roots.

Summaries are for unapproved proposals. A recovered component may be wrong
even if a local graft fixes a real gap. Never infer a character identity
from these counts. Only one literal may enter the Studio shortlist.
"""

import json
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path

from sources import hash_of

from . import HOME


def load(path):
    return json.loads(path.read_bytes())


def require(v, why):
    if not v:
        raise ValueError(why)


def count(rows):
    return {"figures": len({k for k, v in rows}), "candidates": len(set(rows))}


def paired(base, report, checks):
    require(checks["report"] == hash_of(report), "unmatched independent tests")
    d = load(report)
    for key in ["mincho", "gothic", "reference", "source", "phase"]:
        require(d[key] == base[key], "different input " + key)
    require(
        d["review_only"] and d["format"] == 2 and not d.get("frame_checks"),
        "not standard matched review",
    )
    require(
        checks["scope"] == "eligible-improvements" and "figures" not in checks,
        "partial report",
    )
    eligible = {r["figure"]: r for r in base["rows"] if r["eligible"]}
    require(len(eligible) == len(d["rows"]), "different subset")
    needed = {}
    figures = set()
    edits = 0
    native = []
    passed = []
    kept = []
    all_kinds = Counter()
    cuts = Counter()
    for row in d["rows"]:
        name = row["figure"]
        require(name not in figures, "duplicate figure")
        figures.add(name)
        org = eligible[name]
        for k in ["cp", "original", "expanded", "status", "name", "baseline"]:
            require(org[k] == row[k], name + " baseline changed " + k)
        summary = row["composition"]
        edits += summary["grafts_evaluated"]
        n = 0
        for record in summary["alternatives"]:
            proof = record["proof"]
            if "graft" in record:
                require(record["passes_existing_rule"], "unexpected graft")
                g = record["graft"]
                all_kinds[g["kind"]] += 1
                n += 1
                digest = sha256(g["kage"].encode()).hexdigest()
                pair = (name, digest)
                native.append(pair)
                if not proof["regressions"]:
                    passed.append(pair)
                    if proof["improvements"]:
                        kept.append(pair)
            if (
                not proof["regressions"]
                and proof["improvements"]
                and record["passes_existing_rule"]
            ):
                needed[name, record["tile"]] = record
        if n == d["graft_count"]:
            cuts[name] += 1
    good = set()
    stable = Counter()
    rows = []
    for trial in checks["items"]:
        name = trial["figure"]
        proposal = needed.pop((name, trial["tile"]))
        if trial["result"] != "stable":
            continue
        g = proposal.get("graft")
        if not g:
            continue
        require(
            not trial["added"]
            and not trial["print_veto"]
            and trial["existing_rule"]
            and trial["stable"]
            and trial["grids"] == len(checks["grids"]),
            "vetoed edit",
        )
        require(
            sha256(g["kage"].encode()).hexdigest() == trial["candidate"],
            "mismatched repair",
        )
        stable[g["kind"]] += 1
        if g["kind"] in ("role", "along", "stroke") and any(
            k in ("regular", "gothic") for k, t in trial["stable"]
        ):
            good.add((name, trial["candidate"]))
            rows.append(
                {
                    "figure": name,
                    "tile": trial["tile"],
                    "kind": g["kind"],
                    "rootLines": [v + 1 for v in g["remove"]],
                    "evidence": trial["stable"],
                    "digest": trial["candidate"],
                }
            )
    require(not needed, "missing trials")
    return {
        "figures": len(figures),
        "placements": d["summary"]["tried"],
        "proposed": edits,
        "native": count(native),
        "nativeTotal": len(native),
        "printClean": count(passed),
        "eligible": count(kept),
        "eligibleTotal": len(kept),
        "nativeType": all_kinds,
        "printCapHits": cuts,
        "stableType": stable,
        "stable": count(good),
        "items": rows,
        "report": checks["report"],
        "programs": d["component_proposals"],
    }, good


def run(a):
    root = HOME.parent / "review"
    base = root / "verified.json"
    scans = root / "verified-grids.json"
    checks = load(scans)
    require(hash_of(base) == checks["report"], "wrong endpoint run")
    known = {
        (v["figure"], v["candidate"])
        for v in checks["items"]
        if v["result"] == "stable"
        and any(k in ("regular", "gothic") for k, t in v["stable"])
    }
    initial = load(base)
    control = None
    stats = {}
    accepted = {}
    for key in ["graft", *a.controls]:
        path = HOME / key
        trials = load(path / "free.json")
        require(
            trials["grids"] == checks["grids"]
            and trials["freetype"] == checks["freetype"],
            "not the same independent test",
        )
        r, c = paired(initial, path / "review.json", trials)
        require(hash_of(path / "queries.jsonl") == r["programs"], "wrong beam")
        r["checks"] = hash_of(path / "free.json")
        if key == "graft":
            control = c
        else:
            r["commonWithMain"] = count(c & control)
            r["onlyMain"] = count(control - c)
            r["onlyControl"] = count(c - control)
        r["commonWithEndpoint"] = count(c & known)
        stats[key] = r
        accepted[key] = c
        print(
            key,
            r["proposed"],
            r["native"],
            r["eligible"],
            r["stable"],
            r.get("commonWithMain"),
            flush=True,
        )
    brief = stats.pop("graft")
    brief.update(
        {
            "endpoint": {
                "proposed": initial["summary"]["tried"],
                "native": initial["summary"]["native"],
                "eligible": len(checks["items"]),
                "stable": count(known),
                "checks": hash_of(scans),
            },
            "union": count(control | known),
            "new": count(control - known),
            "other": count(known - control),
            "additionalControls": stats,
            "grids": checks["grids"],
            "freetype": checks["freetype"],
            "allMethods": count(set.union(known, *accepted.values())),
        }
    )
    print("union", brief["union"], "across methods", brief["allMethods"])
    a.out.write_text(json.dumps(brief, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    a = ArgumentParser(description=__doc__)
    a.add_argument("out", type=Path)
    a.add_argument("controls", nargs="*")
    run(a.parse_args())
