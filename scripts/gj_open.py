"""Test proposed stroke groups in their real glyph, including open bowls."""

import argparse
import json
import sqlite3
from collections import Counter
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import gj_reuse as reuse
from crown_residual import write
from gj_boundary import STYLES, resolve, usage_cases
from gj_reuse import family
from gj_scattered import BOWL, EXIT, MOUNTAIN, OPEN, gaps


def focus(geometry):
    return sorted(
        {tuple(h["indices"]) for h in geometry if gaps(h) or family(h["name"]) in OPEN}
    )


def experiment(args, data):
    jobs = [j for j in data["jobs"] if j["id"] not in data["protected"]]
    groups = reuse.run(args, "locate", jobs)
    reuse.save(args.out / "locations.jsonl", groups)
    matched = reuse.run(
        args,
        "scan",
        [{**j, "focus": focus(g["geometry"])} for j, g in zip(jobs, groups)],
    )
    reuse.save(args.out / "search.jsonl", matched)
    return matched, reuse.measure(args, data, matched)


def contacts(ctx, kind):
    # Original root positions for the base, expanded neighbor order for a gap.
    return set.intersection(
        *(
            {row[2] if kind == "base" else row[0] for row in ctx[k]["joints"][kind]}
            for k in STYLES
        )
    )


def enclosing(geometry, indices, stems):
    core = set(indices)
    return sorted(
        {
            family(h["name"])
            for h in geometry
            if family(h["name"]) in {MOUNTAIN, EXIT}
            and core < set(h["indices"])
            and stems.intersection(h["indices"])
        }
    )


def shadow(args, jobs, positions):
    rows = reuse.run(args, "blind", jobs)
    input_jobs = []
    cases = []
    for row in rows:
        for c in row["controls"]:
            i = c["position"]
            if (row["id"], i) not in positions:
                continue
            for mode in ("flat", "jitter"):
                cases.append(
                    {
                        "id": row["id"],
                        "position": i,
                        "mode": mode,
                        "expected": c["expected"],
                    }
                )
                input_jobs.append(
                    {"id": row["id"], "gid": 0, "kage": c[mode + "_root"]}
                )
    groups = reuse.run(args, "locate", input_jobs)
    check_jobs = []
    seen = []
    for job, group, case in zip(input_jobs, groups, cases):
        for indices in sorted(
            {
                tuple(h["indices"])
                for h in group["geometry"]
                if family(h["name"]) == BOWL and not gaps(h) and len(h["indices"]) == 3
            }
        ):
            check_jobs.append(
                {**job, "focus": [indices], "region": [indices[0], len(indices)]}
            )
            seen.append((case, indices, group["geometry"]))
    results = []
    for (case, indices, geometry), ctx in zip(
        seen, reuse.run(args, "boundary", check_jobs)
    ):
        # Score only the standalone bowl or the bowl contained in a hidden
        # component. The detector has not seen the name or expected indices.
        i = case["position"]
        name = family(case["expected"])
        if (
            name == BOWL
            and indices[0] == i
            or name == MOUNTAIN
            and indices[0] == i + 1
            or name == EXIT
            and indices[0] in [i + 1, i + 4]
        ):
            stems = contacts(ctx, "base")
            results.append(
                {
                    **case,
                    "index": indices[0],
                    "touches": len(stems),
                    "larger": " ".join(enclosing(geometry, indices, stems)),
                }
            )
    return results


def layers(card, choice):
    indices = choice["trial"]["indices"]
    start = indices[0]
    span = indices[-1] + 1 - start
    return [
        {**card["job"], "focus": [indices], "region": [start, span]},
        {
            **choice["job"],
            "focus": [[start]],
            "region": [start, span + 1 - len(indices)],
        },
    ]


def inspect_choices(args, cards, extra):
    geometry = reuse.unique(reuse.read_cases(args.out / "locations.jsonl"))
    checks = []
    for n, card in cards.items():
        if not card["choices"]:
            continue
        prior = card["balanced"]
        card["prior"] = prior
        if prior != "candidate":
            continue
        c = card["choices"][0]
        t = c["trial"]
        if family(t["name"]) == BOWL and t["count"] == 3:
            indices = list(range(t["first"], t["first"] + 3))
            checks.append((n, card, {**c, "trial": {**t, "indices": indices}}, "base"))
    for n, card in extra.items():
        seen = set()
        for c in card["trials"]:
            t = c["trial"]
            key = (tuple(t["indices"]), family(t["name"]))
            if key in seen or c["issues"] or not gaps(t):
                continue
            seen.add(key)
            checks.append((n, card, c, "gap"))
        # Show the best attempt at the complete mountain even if quality vetoed it.
        mountains = [
            c for c in card["trials"] if family(c["trial"]["name"]) == MOUNTAIN
        ]
        if mountains and all(c["issues"] for c in mountains):
            checks.append((n, card, mountains[0], "mountain"))
    views = iter(
        reuse.run(
            args, "boundary", [j for _, card, c, _ in checks for j in layers(card, c)]
        )
    )
    audit = []
    displays = []
    for n, card, c, kind in checks:
        before, after = next(views), next(views)
        t = c["trial"]
        if kind == "base":
            stems = contacts(before, "base")
            larger = enclosing(geometry[n]["geometry"], t["indices"], stems)
            reason = "part" if larger else "stem" if stems else ""
            if larger:
                card["balanced"] = "boundary"
            card["reason"] = reason
        else:
            linked = contacts(before, "skipped") | contacts(after, "skipped")
            reason = "in_between" if linked else "uncertain"
            if kind == "mountain":
                reason = "whole"
            # A skipped stroke changes draw order. Keep this arm diagnostic.
            displays.append(
                (
                    n,
                    {
                        **card,
                        "choices": [c],
                        "prior": "diagnostic",
                        "balanced": "diagnostic",
                        "reason": reason,
                    },
                )
            )
        audit.append(
            {
                "id": n,
                "kind": kind,
                "name": t["name"],
                "indices": t["indices"],
                "reason": reason,
                "issues": c["issues"],
                "before": before,
                "after": after,
            }
        )
    reuse.save(args.out / "joints.jsonl", audit)
    return {
        "groups": sum(gaps(h) > 0 for m in geometry.values() for h in m["geometry"]),
        "quality_pass": len({r["id"] for r in audit if r["kind"] == "gap"}),
        "isolated": len({r["id"] for r in audit if r["reason"] == "uncertain"}),
        "bowls": {
            r["id"]: r["reason"] or "clear" for r in audit if r["kind"] == "base"
        },
    }, displays


def neighborhood(t):
    fields = t["balanced"].split(":")
    x = list(map(float, fields[3:7]))
    for step in (0.2, 0.5, 1.0):
        for shift in product((-step, 0, step), repeat=4):
            if not any(shift):
                continue
            coords = [f"{round(a + b, 1) or 0:g}" for a, b in zip(x, shift)]
            yield {**t, "balanced": ":".join(fields[:3] + coords + fields[7:])}


def refine(args, data, matched):
    jobs = reuse.unique(data["jobs"])
    trials = [
        (reuse.replace(jobs[m["id"]], h, "balanced", data["lib"]), h)
        for m in matched
        for t in m["trials"]
        if family(t["name"]) == MOUNTAIN and "balanced" in t
        for h in neighborhood(t)
    ]
    print("extra placements", len(trials), flush=True)
    return trials, reuse.measurements(
        args, [job for job, t in trials]
    ) if trials else []


def evaluate(args, data):
    gw = SimpleNamespace(bin=args.bin, out=args.out / "glyphwiki")
    gw.out.mkdir()
    db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        units, jobs, positions, dump = usage_cases(db, data["lib"]["names"], OPEN)
    finally:
        db.close()
    (gw.out / "library.json").write_text(json.dumps(units))
    results = shadow(gw, jobs, positions)
    write(gw.out / "contacts.tsv", results)
    stats = {
        "dump": dump,
        "positions": dict(Counter(family(n) for n in positions.values())),
    }
    for mode in ("flat", "jitter"):
        stats[mode] = {}
        for name in sorted(OPEN):
            group = [
                r
                for r in results
                if r["mode"] == mode and family(r["expected"]) == name
            ]
            stats[mode][name] = {
                "detected": len(group),
                "contact": sum(bool(r["touches"]) for r in group),
                "larger": sum(bool(r["larger"]) for r in group),
            }
    return stats


def grid(args, data, matched, cards):
    trials, rows = refine(args, data, matched)
    results = []
    for (job, t), row in zip(trials, rows):
        n = job["id"]
        card = cards[n]
        if (
            row["id"] != n
            or row["reference"] != card["reference"]
            or row["result"]["kage"] != job["kage"]
        ):
            raise ValueError("grid trial changed")
        result = row["result"]
        issues = reuse.regressions(result, card["base"])
        results.append(
            {
                "id": n,
                "entry": t["balanced"],
                "issues": " ".join(issues),
                **{k: result[k] - card["base"][k] for k in reuse.SIZES},
            }
        )
    write(args.out / "grid.tsv", results)
    return {"evaluated": len(results), "passed": sum(not r["issues"] for r in results)}


def original(args, data):
    matches = reuse.scan(args, data)
    cards = reuse.classify(data, matches, reuse.measure(args, data, matches))
    resolve(args, cards, matches)
    ctrl = reuse.controls(
        reuse.run(
            args,
            "controls",
            [j for j in data["jobs"] if j["id"] not in data["protected"]],
        )
    )
    return matches, cards, ctrl


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path)
    p.add_argument("--refine", action="store_true")
    args = reuse.cli(p)
    if any(args.out.iterdir()):
        p.error("choose an empty output directory")
    data = reuse.prepare(args)
    base, cards, ctrl = original(args, data)
    subset = SimpleNamespace(**vars(args))
    subset.out = args.out / "scattered"
    subset.out.mkdir()
    (subset.out / "library.json").write_text(json.dumps(data["lib"]))
    matched, rows = experiment(subset, data)
    extra = reuse.classify(data, matched, rows)
    audit, displays = inspect_choices(subset, cards, extra)
    summary = reuse.stats(args, data, base, cards, ctrl)
    summary["scattered"] = audit
    if args.db:
        summary["open_controls"] = evaluate(args, data)
    if args.refine:
        summary["additional"] = grid(subset, data, matched, extra)
    reuse.gallery(args, data, cards, summary, displays)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
