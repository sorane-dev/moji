"""Evaluate KAGE stretch recovery and wrong-location choices with missing families."""

import argparse
import json
import random
import re
import sqlite3
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import gj_reuse as reuse
from build_part_usage import ROOT, digest
from crown_residual import write
from gj_boundary import resolved_cases
from gj_contacts import Boundary, graph_cases, resolve_boxes, sample, staged
from gj_reuse import family


def stretched_parents(db, names, excluded):
    """Use all encoded parents with stretch fields outside the previous sample."""
    locations = {}
    for name in names:
        for parent, i in db.execute(
            "SELECT parent,ordinal FROM placement WHERE part=? AND entry NOT LIKE '99:0:0:%'",
            (name,),
        ):
            if parent not in excluded and re.fullmatch(r"u[0-9a-f]{4,5}", parent):
                locations[parent, i] = name
    return resolved_cases(db, names, locations)


def without_family(hits, expected):
    # The Rust index enumerates every compatible hit independently. Filtering
    # before ranking is equivalent to deleting a family from both name lists.
    return [h for h in hits if family(h["name"]) != family(expected)]


def select(args, inputs, graphs, pools, primary):
    groups, results = [], []
    for job, graph, hits in zip(inputs, graphs, pools):
        initial = [h for h in hits if h["name"] in primary]
        chosen, route = staged(graph, initial, hits)
        groups.append((job, initial or hits))
        results.append({"route": route, "choices": {"graph": chosen}})
    resolve_boxes(args, groups, results)
    return [r["choices"]["box"] for r in results]


def location(choice, hits):
    """Only applies to single-choice retrieval. Disjoint patches are independent
    in the rendering experiment and are not vetoed there."""
    if not choice:
        return "unresolved"
    occupied = set(choice["indices"])
    others = [h for h in hits if occupied.isdisjoint(h["indices"])]
    if any(h["replayed"] for h in others):
        return "other_replayed"
    if choice["replayed"]:
        return "replayed"
    if any(h["bounded"] or h.get("joint") for h in others):
        return "other_near"
    return "bounded" if choice["bounded"] or choice.get("joint") else "approximate"


def score(case, h):
    if not h:
        return "held"
    if set(case["indices"]).isdisjoint(h["indices"]):
        return "disjoint"
    if case["indices"] != h["indices"]:
        return "overlap"
    if family(case["expected"]) != family(h["name"]):
        return "family"
    return "match"


def label(h):
    return ",".join(map(str, h["indices"])) if h else ""


def compare(args, cases, inputs, graphs, before, after, primary, omit):
    if any(len(rows) != len(cases) for rows in (inputs, graphs, before, after)):
        raise ValueError("incomplete probe data")
    if omit:

        def remove(pools):
            return [
                without_family(hits, c["expected"]) for c, hits in zip(cases, pools)
            ]

        before, after = remove(before), remove(after)
    if getattr(args, "noisy_stretch", False):
        after = [reuse.prefer_replayed(hits) for hits in after]
    base = select(args, inputs, graphs, before, primary)
    fitted = select(args, inputs, graphs, after, primary)
    for c, a, b, hits in zip(cases, base, fitted, after):
        status = location(b, hits)
        yield {
            **c,
            "indices": label(c),
            "omitted": omit,
            "baseline": score(c, a),
            "previous_name": a["name"] if a else "",
            "previous_indices": label(a),
            "stretch": score(c, b),
            "name": b["name"] if b else "",
            "selected_indices": label(b),
            "seed": b["seed"] if b else "",
            "rms": b["rms"] if b else "",
            "location": status,
            "guarded": score(
                c, b if status in ("replayed", "bounded", "approximate") else None
            ),
            "bounded": score(c, b if status in ("replayed", "bounded") else None),
            "strict": score(c, b if status == "replayed" else None),
        }


def perturb(kage, seed):
    """Perturb every explicit stroke, including unrelated ones. Input comes
    from the normalized blind exporter, so all fields after tail are points."""
    rng = random.Random(seed)
    fields = kage.split("$")
    for i, entry in enumerate(fields):
        cols = entry.split(":")
        if cols[0] in ("0", "99"):
            continue
        for j in range(3, len(cols)):
            cols[j] = f"{float(cols[j]) + rng.randint(-20, 20) / 10:.1f}"
        fields[i] = ":".join(cols)
    return "$".join(fields)


def seeded_probes(cases, inputs, seeds):
    extra, jobs = [], []
    for case, job in zip(cases, inputs):
        if case["mode"] != "flat_gap":
            continue
        for seed in seeds:
            extra.append({**case, "mode": f"random_{seed}"})
            raw = perturb(job["kage"], f"{seed}/{case['id']}/{case['position']}")
            jobs.append({"id": str(len(jobs)), "gid": 0, "kage": raw})
    return extra, jobs


def experiment(args, name, lib, jobs, primary, positions=None):
    run = SimpleNamespace(out=args.out / name, bin=args.bin)
    run.out.mkdir()
    (run.out / "library.json").write_text(json.dumps(lib))
    cases, inputs = graph_cases(run, jobs, positions)
    if args.noise_seed:
        cases, inputs = seeded_probes(cases, inputs, args.noise_seed)
    graphs = [Boundary(row) for row in reuse.run(run, "contacts", inputs)]
    before = [r["geometry"] for r in reuse.run(run, "locate", inputs)]
    run.recover_stretch = True
    run.noisy_stretch = args.noisy_stretch
    run.noisy_all = args.noisy_all
    after = [r["geometry"] for r in reuse.run(run, "locate", inputs)]
    summary = {"parents": len(jobs)}
    for arm, omit in [("available", False), ("withheld", True)]:
        rows = list(compare(run, cases, inputs, graphs, before, after, primary, omit))
        write(run.out / (arm + ".tsv"), rows)
        summary[arm] = {}
        for mode in sorted({r["mode"] for r in rows}):
            group = [r for r in rows if r["mode"] == mode]
            summary[arm][mode] = {
                "n": len(group),
                **{
                    k: dict(Counter(row[k] for row in group))
                    for k in ("baseline", "stretch", "guarded", "bounded", "strict")
                },
            }
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--catalog",
        type=Path,
        default=ROOT / "crates/moji-kage-editor/public/gj-catalog.json",
    )
    p.add_argument("--bin", type=Path, default=ROOT / "target/release/examples")
    p.add_argument("--dictionary", type=Path)
    p.add_argument("--db", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--noise-seed",
        type=int,
        action="append",
        default=[],
        help="use these random seeds on all explicit strokes of the interleaved probes instead of the fixed probes",
    )
    noise = p.add_mutually_exclusive_group()
    noise.add_argument(
        "--noisy-stretch",
        action="store_true",
        help="allow bounded coordinate errors and interior pivots",
    )
    noise.add_argument(
        "--noisy-all",
        action="store_true",
        help="also deform short subsets and compete with precise placements",
    )
    args = p.parse_args()
    if len(set(args.noise_seed)) != len(args.noise_seed):
        p.error("duplicate noise seed")
    if args.out.exists() and any(args.out.iterdir()):
        p.error("choose an empty output directory")
    args.out.mkdir(parents=True, exist_ok=True)
    doc = json.loads(args.catalog.read_text())
    lib, primary, _ = reuse.library(
        doc, json.loads(args.dictionary.read_text()) if args.dictionary else []
    )
    jobs = [
        {"id": item["glyphwiki_name"], "gid": 0, "kage": item["kage"]}
        for item in doc["items"]
        if not reuse.locked(item)
    ]
    summary = {
        "catalog": digest(args.catalog),
        "dictionary": digest(args.dictionary) if args.dictionary else None,
        "binary": digest(args.bin / "gj_reuse"),
        "names": len(lib["names"]),
        "noise_seeds": args.noise_seed,
        "noisy_stretch": args.noisy_stretch,
        "noisy_all": args.noisy_all,
        "gj": experiment(args, "gj", lib, jobs, primary),
    }
    if args.db:
        db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            units, parents, positions, dump = sample(db, lib["names"], primary)
            extra, more, sites, _ = stretched_parents(
                db, lib["names"], {p["id"] for p in parents}
            )
        finally:
            db.close()
        summary["dump"] = dump
        summary["glyphwiki"] = experiment(
            args, "glyphwiki", units, parents, primary, positions
        )
        summary["stretched"] = experiment(
            args, "stretched", extra, more, primary, sites
        )
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
