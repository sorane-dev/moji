"""Compare retrieval methods while freezing the original samples and selection."""

import csv
import json
from collections import Counter
from pathlib import Path

from crown_missing import cli, code, dictionary, frozen, job_set, read_cases, run, save
from crown_rank import choose, controls, correspondences, diagnose, evaluate, measure


def prepare(args):
    if args.out.resolve() in {
        d.resolve()
        for d in (
            args.joint,
            args.previous,
            args.strokes,
            args.strokes / "second",
            args.usage,
            args.baseline,
        )
    }:
        raise ValueError("choose a separate output directory")
    args.out.mkdir(parents=True, exist_ok=True)
    db, excluded, rows = frozen(args)
    samples = dictionary(db, excluded, min_hosts=2)
    frequent = [d for d in samples if d["support"] >= 10]
    for folder in (args.joint, args.previous):
        if frequent != json.loads((folder / "catalog.json").read_text()):
            raise ValueError("old dictionary or donor order changed")
    catalog = frequent + [d for d in samples if d["support"] < 10]
    (args.out / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False))
    jobs = list(job_set(args, rows))
    natural = read_cases(args.joint / "natural.jsonl")
    groups = {
        "natural": [(j, None) for j in jobs],
        **controls(db, rows, jobs, frequent, natural),
    }
    return db, rows, catalog, groups


def extra(args, group, pairs, baseline):
    jobs = []
    if [j["id"] for j, k in pairs] != [t["id"] for t in baseline]:
        raise ValueError("mismatched cases")
    for (job, _), prior in zip(pairs, baseline):
        seen = [[], []]
        for s in prior["search"]["slots"]:
            seen[s["slot"] - 1] = sorted(
                {t["index"] for t in s["trials"] if not t.get("previous")}
            )
        jobs.append({**job, "seen": seen})
    print("search", group, len(jobs), flush=True)
    supplements = run(args, jobs, rank=True)
    for old, new in zip(baseline, supplements):
        if any(old[k] != new[k] for k in ("reference", "original", "before")) or old[
            "search"
        ].get("original") != new["search"].get("original"):
            raise ValueError("reference or trial changed " + old["id"])

        def fixed(r):
            return [
                {k: v for k, v in s.items() if k not in ("trials", "swaps")}
                for s in r["search"]["slots"]
            ]

        if fixed(old) != fixed(new):
            raise ValueError("control placement changed " + old["id"])
    save(args.out / (group + "-extra.jsonl"), supplements)
    return supplements


# Each path adds up to four distinct families per stroke count and slot.
# Preserve every earlier placement in all arms, including the +1 fallback.
PATHS = {
    "base": set(),
    "deeper": {"deeper"},
    "partial": {"partial"},
    "rare": {"rare"},
    "plain": {"deeper", "rare"},
    "expanded": {"partial", "rare_partial"},
}


def combine(old, new):
    if old["id"] != new["id"]:
        raise ValueError("results out of order")
    search = old["search"]
    extra = new["search"]["slots"]
    if [s["slot"] for s in search["slots"]] != [s["slot"] for s in extra]:
        raise ValueError("slots changed")
    slots = []
    for s, e in zip(search["slots"], extra):
        if any(not t.get("paths") for t in e["trials"]):
            raise ValueError("unattributed candidate")
        slots.append({**s, "trials": s["trials"] + e["trials"]})
    return {**old, "search": {**search, "slots": slots}}


def restrict(search, paths):
    return {
        **search,
        "slots": [
            {
                **s,
                "trials": [
                    t
                    for t in s["trials"]
                    if "paths" not in t or not paths.isdisjoint(t["paths"])
                ],
            }
            for s in search["slots"]
        ],
    }


# Match the Han ranges of the frozen benchmark (milestone/corpus.py).
def han(base):
    n = int(base[1:], 16)
    return any(
        lo <= n <= hi
        for lo, hi in (
            (0x3400, 0x4DBF),
            (0x4E00, 0x9FFF),
            (0xF900, 0xFAFF),
            (0x20000, 0x2EE5F),
            (0x2F800, 0x2FA1F),
            (0x30000, 0x3347F),
        )
    )


def screened(search, allowed):
    return {
        **search,
        "slots": [
            {
                **s,
                "trials": [
                    t for t in s["trials"] if "paths" not in t or t["index"] in allowed
                ],
            }
            for s in search["slots"]
        ],
    }


def rules(catalog):
    common = {(code(d), d["role"]) for d in catalog if d["support"] >= 10}
    cjk = {i for i, d in enumerate(catalog) if han(code(d))}
    known = {i for i in cjk if (code(catalog[i]), catalog[i]["role"]) in common}
    return common, cjk, known


METHODS = (*PATHS, "han", "joint")


def compare(search, catalog, old, cjk, known):
    views = {m: restrict(search, paths) for m, paths in PATHS.items()}
    views["han"] = screened(views["expanded"], cjk)
    views["joint"] = screened(views["expanded"], known)
    evidence = correspondences(old)
    choices = {
        m: choose(view, catalog, True, corresponding=evidence)
        for m, view in views.items()
    }
    return views, {m: v[0] for m, v in choices.items()}, choices["joint"][1]


def assessor(catalog, examples):
    common, cjk, known = rules(catalog)

    def assess(db, row, group, key, trial, old, catalog, families):
        views, picks, reason = compare(trial["search"], catalog, old, cjk, known)
        fields, p = evaluate(
            db,
            row,
            group,
            key,
            {**trial, "search": views["joint"]},
            catalog,
            common,
            picks,
            reason,
        )
        # Account for the fate of the very same missing slots in each arm.
        for idx in (1, 2):
            expected = fields.get(f"slot{idx}_wanted")
            if not expected:
                continue
            for method in PATHS:
                pool = common if method in ("base", "deeper", "partial") else families
                fields[f"{method}_slot{idx}_stage"] = diagnose(
                    views[method], catalog, pool, idx, expected, picks[method]
                )
        if fields["prior_match"] and fields["expanded"] == "damage":
            risk = picks["expanded"]
            i = risk["slot"]
            donor = catalog[risk["index"]]
            examples.append(
                {
                    "id": row["id"],
                    "group": group,
                    "risk": True,
                    "joint": "damage",
                    "from_part": row["parts"][i],
                    "expected": code({"name": row["parts"][i]}),
                    "to_part": donor["name"],
                    "role": donor["role"],
                    "reference": trial["reference"],
                    "input": trial["original"],
                    "image": risk["fit"]["image"],
                    "before": trial["before"]["iou"],
                    "after": risk["fit"]["iou"],
                    "hosts": donor["support"],
                }
            )
        return fields, p

    return assess


def compare_stages(args, group, stats):
    with (args.out / (group + "-audit.tsv")).open() as f:
        records = list(csv.DictReader(f, delimiter="\t"))
    with (args.joint / (group + "-audit.tsv")).open() as f:
        before = list(csv.DictReader(f, delimiter="\t"))
    if len(records) != len(before):
        raise ValueError("missing benchmark results")
    for old, row in zip(before, records):
        for a, b in (
            ("id", "id"),
            ("joint", "base"),
            ("joint_choice", "base_choice"),
            ("joint_pair", "base_pair"),
            ("slot1_stage", "base_slot1_stage"),
            ("slot2_stage", "base_slot2_stage"),
        ):
            if (old.get(a) or "") != (row.get(b) or ""):
                raise ValueError("baseline changed: " + row["id"] + " " + a)
    diff = {}
    for method in (*PATHS, "joint"):
        prefix = "" if method == "joint" else method + "_"
        stages = Counter()
        lost = Counter()
        for r in records:
            if group == "natural" and r["searchable"] != "True":
                continue
            for i in (1, 2):
                k = f"slot{i}_stage"
                if r.get(k):
                    stages[r[prefix + k]] += 1
                    if r["base_" + k] in ("no_family", "no_retrieval"):
                        lost[r[prefix + k]] += 1
        diff[method] = {
            "stages": dict(stages),
            "previously_missing": dict(lost),
            "recovered": sum(
                r["base"] != "match" and r[method] == "match" for r in records
            ),
            "lost": sum(r["base"] == "match" and r[method] != "match" for r in records),
        }
    stats["comparison"] = diff


def report(args, db, rows, catalog, groups):
    cards = []
    risks = []
    summary = {}
    assess = assessor(catalog, risks)
    for group, pairs in groups.items():
        base = read_cases(args.joint / (group + ".jsonl"))
        added = extra(args, group, pairs, base)
        if len(base) != len(added):
            raise ValueError("incomplete search")
        raw = [combine(x, y) for x, y in zip(base, added)]
        stats, examples = measure(
            args,
            db,
            rows,
            group,
            pairs,
            raw,
            catalog,
            assessor=assess,
            methods=METHODS,
            prior_dir=args.joint,
        )
        compare_stages(args, group, stats)
        print(group, stats["joint"], flush=True)
        summary[group] = stats
        cards.extend(examples)
    (args.out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    template = Path(__file__).with_name("crown_rank.html").read_text()
    data = json.dumps(
        {"stats": summary, "cards": cards + risks, "retrieval": True},
        ensure_ascii=False,
    ).replace("<", "\\u003c")
    (args.out / "index.html").write_text(template.replace("__REPORT__", data))


if __name__ == "__main__":
    args = cli(ranking=True, retrieval=True)
    report(args, *prepare(args))
