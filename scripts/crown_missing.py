"""Look for one missing stroke in separable lower components, offline."""

import argparse
import csv
import hashlib
import json
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from build_part_usage import digest
from crown_refine import read_cases
from crown_report import hit, holds
from crown_search import part, unwrap
from crown_strokes import draw, fonts
from crown_usage import GRASS, Dictionary, unicode_base


def dictionary(db, excluded, *, min_hosts=10):
    if min_hosts < 1:
        raise ValueError("expected a positive number of hosts")
    # The SQL filter is just an upper bound. Count distinct host families
    # after removing test characters, their variants and the grass structures.
    viable = set()
    for name, role in db.execute(
        """
        SELECT part,role FROM placement
        WHERE role IN ('left','right','top','bottom')
        GROUP BY part,role HAVING count(*)>=?
    """,
        (min_hosts,),
    ):
        base = unicode_base(name)
        if base and base not in GRASS and base not in excluded:
            viable.add((base, role))
    d = Dictionary(db, excluded)
    result = []
    for base, role in sorted(viable):
        seen = set()
        for item in d.donors(base, role):
            if item["support"] < min_hosts or len(seen) >= 2:
                break
            deps = d.tree(item["name"])
            if not deps or any(unicode_base(k) in excluded for k in deps):
                continue
            body = unwrap(deps[item["name"]], deps)
            if body in seen:
                continue
            seen.add(body)
            result.append({**item, "role": role, "deps": deps})
    return result


def frozen(args):
    meta = json.loads((args.baseline / "run.json").read_text())
    if (
        meta["index_sha256"] != digest(args.data / "index.tsv")
        or meta["preset"] != "mincho-v5"
        or not meta["refined"]
    ):
        raise ValueError("expected refined mincho-v5 inputs")
    db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA mmap_size=600000000")
    sha = db.execute("SELECT value FROM metadata WHERE key='dump_sha256'").fetchone()[0]
    note = json.loads((args.data / "meta.json").read_text())["build_info"]["dump_note"]
    if note != "glyphwiki-sha256:" + sha[:12]:
        raise ValueError("wrong dictionary version")
    all_rows = read_cases(args.baseline / "cases.jsonl")
    excluded = GRASS | {
        "u" + r["cp"].split("_")[0][2:].lower() for r in all_rows if r["group"] != "gj"
    }
    rows = {
        r["id"]: r
        for r in all_rows
        if r.get("fit") and r["group"] in ("grass", "split", "gj")
    }
    for r in rows.values():
        r["parts"] = [part(e) for e in r["fit"]["kage"].split("$")]
    for directory in [args.usage, args.strokes, args.strokes / "second"]:
        for r in read_cases(directory / "changes.jsonl"):
            old = rows[r["id"]]
            if (
                r["fit"]["before"] != old["fit"]["quality"]
                or r["slot"] != old["slot"]
                or r["choices"] != old["choices"]
            ):
                raise ValueError("incompatible experiments")
            r["parts"] = [
                old["parts"][i] if part(e).startswith("local-stroke-") else part(e)
                for i, e in enumerate(r["fit"]["kage"].split("$"))
            ]
            rows[r["id"]] = r
    return db, excluded, rows


def cli(
    *,
    ranking=False,
    retrieval=False,
    placement=False,
    oracle=False,
    residual=False,
    paired=False,
    compare=False,
):
    p = argparse.ArgumentParser(
        description="Compare renderer versions and GJ catalogs on the same references"
        if compare
        else "Compare simultaneous and independent placements"
        if paired
        else "Compare fixed-budget component retrieval"
        if residual
        else "Evaluate held-out component placements"
        if oracle
        else "Benchmark component ranking"
        if ranking
        else __doc__
    )
    if compare or paired:
        p.add_argument("--residual-results", type=Path, required=True)
    if compare:
        p.add_argument("--selected", type=Path)
        for name in ("cross", "catalog-before", "catalog-after"):
            p.add_argument("--" + name, type=Path, required=True)
        p.add_argument(
            "--engine",
            action="append",
            nargs=2,
            required=True,
            metavar=("LABEL", "BINARY"),
        )
    if residual:
        p.add_argument("--diagnosis", type=Path, required=True)
    if oracle or residual:
        p.add_argument("--placed", type=Path, required=True)
    if placement:
        p.add_argument("--retrieved", type=Path, required=True)
    if retrieval:
        p.add_argument("--joint", type=Path, required=True)
    if ranking:
        p.add_argument("--previous", type=Path, required=True)
    for key in ("baseline", "usage", "strokes", "db", "fonts", "out"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--data", type=Path, default=Path("site/public/fit-gap/data"))
    p.add_argument(
        "--fitter", type=Path, default=Path("target/release/examples/crown_fit")
    )
    return p.parse_args()


def glyph(db, name):
    """Resolve identity aliases only. Only scoring and synthetic controls use the hidden tree."""
    for _ in range(16):
        found = db.execute("select raw from glyph where name=?", (name,)).fetchone()
        if not found:
            return ""
        raw = found[0]
        child = part(raw)
        if not child or unwrap(raw, {child: "!"}) != "!":
            return raw
        name = child
    return ""


def identity(db, row):
    if not row["target"]:
        return None
    inputs = glyph(db, row["id"]).split("$")
    if len(inputs) != 2 or unicode_base(part(inputs[1])) != f"u{ord(row['target']):x}":
        return None
    sub = glyph(db, part(inputs[1])).split("$")
    codes = [unicode_base(part(e)) for e in sub]
    if len(codes) == 2 and all(codes):
        return codes
    return None


def job_set(args, rows):
    with (args.data / "index.tsv").open() as f:
        index = list(csv.DictReader(f, delimiter="\t"))
    for r in rows.values():
        if len(r["parts"]) != 3:
            continue
        row = index[r["slot"]]
        if row["kage"] != r["id"] or row["cp"] != r["cp"]:
            raise ValueError("wrong index row")
        yield {
            "id": r["id"],
            "gid": int(row["gid"]),
            "src": int(row["src"]),
            "kage": r["fit"]["kage"],
            "deps": r["deps"],
        }


def run(args, jobs, *, rank=False):
    with (
        tempfile.TemporaryFile(mode="w+") as data,
        tempfile.TemporaryFile(mode="w+") as output,
    ):
        for job in jobs:
            print(json.dumps(reachable(job), separators=(",", ":")), file=data)
        data.seek(0)
        subprocess.run(
            [
                args.fitter.resolve(),
                "--rank" if rank else "--missing",
                args.out / "catalog.json",
                *fonts(args.fonts),
            ],
            stdin=data,
            stdout=output,
            check=True,
        )
        output.seek(0)
        results = [json.loads(x) for x in output]
    if [r["id"] for r in results] != [j["id"] for j in jobs]:
        raise ValueError("incomplete results")
    return results


def scan(args, rows):
    jobs = list(job_set(args, rows))
    results = run(args, jobs)
    for t in results:
        f = rows[t["id"]]["fit"]
        if (
            f["reference"] != t["reference"]
            or f["image"] != t["original"]
            or f["quality"] != t["before"]
        ):
            raise ValueError("cannot reproduce " + t["id"])
    save(args.out / "scan.jsonl", results)


def save(path, rows):
    with path.open("w") as f:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False), file=f)


def ablations(db, rows, jobs):
    # A separate test, one deterministic omission per known base character.
    # No seeding with the correct component or its box in the dictionary.
    seen = set()
    for job in jobs:
        row = rows[job["id"]]
        cp = row["cp"].split("_")[0]
        if cp in seen or holds(row) or not row["target"] or not hit(row, 1):
            continue
        codes = identity(db, row)
        if not codes or codes != [unicode_base(name) for name in row["parts"][1:]]:
            continue
        entries = job["kage"].split("$")
        options = []
        for i, e in enumerate(entries[1:], 1):
            name = part(e)
            if name.startswith("local-") or not name:
                continue
            raw = unwrap(job["deps"][name], job["deps"])
            strokes = raw.split("$")
            if len(strokes) >= 3 and all(
                s.split(":")[0] in ("1", "2", "3", "4", "6", "7") for s in strokes
            ):
                options.extend((i, j, strokes) for j in range(len(strokes)))
        if not options:
            continue
        seed = int(hashlib.sha256(cp.encode()).hexdigest(), 16)
        i, j, strokes = options[seed % len(options)]
        key = "local-omission"
        if key in job["deps"]:
            raise ValueError("private component name already in use")
        fields = entries[i].split(":")
        fields[7] = key
        entries[i] = ":".join(fields)
        deps = {**job["deps"], key: "$".join(strokes[:j] + strokes[j + 1 :])}
        seen.add(cp)
        yield (
            {**job, "kage": "$".join(entries), "deps": deps},
            {"slot": i, "removed": j, "code": codes[i - 1]},
        )


def reachable(job):
    """Discard unused definitions, including the removed part of a synthetic control."""
    keep = {}

    def visit(raw):
        for e in raw.split("$"):
            name = part(e)
            if name and name not in keep:
                keep[name] = job["deps"][name]
                visit(keep[name])

    visit(job["kage"])
    return {**job, "deps": keep}


def code(item):
    return unicode_base(item["name"])


def select(trials, catalog, margin=0.005):
    """Rank without access to the hidden identities or the omitted stroke."""
    leaders = {}
    for t in trials:
        if "fit" not in t or min(t["support"], default=0) < 0.50:
            continue
        gains = [
            t[k] - t[base] for k, base in (("iou", "control"), ("iou256", "control256"))
        ]
        if min(gains) < 0.003:
            continue
        key = t["slot"], code(catalog[t["donor"]])
        gain = sum(gains) / 2
        if key not in leaders or leaders[key][0] < gain:
            leaders[key] = gain, t
    if not leaders:
        return None, False
    ranked = sorted(leaders.values(), key=lambda entry: -entry[0])
    return ranked[0][1], len(ranked) > 1 and ranked[0][0] - ranked[1][0] < margin


def assess(db, row, result, catalog, omission=None):
    search = result["search"]
    trials = search["trials"]
    pick, tied = select(trials, catalog)
    # Reveal labels only after picking. Compare children in definition order.
    expected = identity(db, row)
    prior = [unicode_base(n) for n in row["parts"][1:]]
    fields = {
        "id": result["id"],
        "cp": row["cp"],
        "group": row["group"],
        "lower": row["choices"][0]["char"],
        "prior_kept": not holds(row),
        "roles": " ".join(search.get("roles", [])),
        "regions": len(search["gaps"]),
        "trials": len(trials),
        "covered": any("viable" in t for t in trials),
        "safe": any("fit" in t for t in trials),
        "comparable": bool(expected),
        "original_match": bool(expected and prior == expected),
        "changed": False,
        "tied": tied,
    }
    if omission:
        fields.update(
            removed=omission["removed"] + 1,
            omitted_slot=omission["slot"],
            in_pool=any(
                t["slot"] == omission["slot"]
                and code(catalog[t["donor"]]) == omission["code"]
                for t in trials
            ),
        )
    if not pick:
        return fields, None
    item = catalog[pick["donor"]]
    i = pick["slot"]
    target = expected[i - 1] if expected else None
    match = (
        code(item) == target and (not omission or i == omission["slot"])
        if expected
        else None
    )
    after = list(prior)
    after[i - 1] = code(item)
    fields.update(
        changed=not tied,
        slot=i,
        previous=row["parts"][i],
        proposed=item["name"],
        sibling=prior[2 - i],
        sibling_wanted=expected[2 - i] if expected else None,
        wanted=target,
        match=match,
        sibling_match=(prior[2 - i] == expected[2 - i]) if expected else None,
        pair_match=(after == expected) if expected else None,
        host=item["parent"],
        hosts=item["support"],
        added=pick["extra"] + 1,
        pixels=pick["covered"],
        before=result["before"]["iou"],
        control=pick["control"],
        after=pick["iou"],
        before256=pick["base256"],
        control256=pick["control256"],
        after256=pick["iou256"],
        weakest=min(pick["support"]),
    )
    return fields, pick


def summarize(audit):
    eligible = [r for r in audit if r["roles"]]
    suggestions = [r for r in audit if r["changed"]]

    def scores(items):
        return {
            "proposed": len(items),
            "match": sum(r["match"] is True for r in items),
            "mismatch": sum(r["match"] is False for r in items),
            "unknown": sum(r["match"] is None for r in items),
            "abstain": len(audit) - len(items),
        }

    return {
        "total": len(audit),
        "separated": len(eligible),
        "comparable": sum(r["comparable"] for r in eligible),
        "prior_correct": sum(r["original_match"] for r in eligible),
        "gap": sum(r["regions"] > 0 for r in eligible),
        "searched": sum(r["trials"] > 0 for r in eligible),
        "trials": sum(r["trials"] for r in audit),
        "covered": sum(r["covered"] for r in audit),
        "safe": sum(r["safe"] for r in audit),
        "before_margin": scores([r for r in audit if r["changed"] or r["tied"]]),
        "after_margin": scores(suggestions),
        "correct_to_wrong": sum(
            r["original_match"] and r["pair_match"] is False for r in suggestions
        ),
        "wrong_to_correct": sum(
            not r["original_match"] and r["pair_match"] is True for r in suggestions
        ),
        "in_pool": sum(r["in_pool"] for r in audit)
        if audit and "in_pool" in audit[0]
        else None,
    }


def measure(args, db, rows, catalog, inputs, results, synthetic=False):
    changes = []
    cards = []
    replay = []
    audit = []
    if len(inputs) != len(results):
        raise ValueError("incomplete scan")
    for (job, omission), result in zip(inputs, results):
        if job["id"] != result["id"]:
            raise ValueError("out of order")
        row = rows[job["id"]]
        fields, pick = assess(db, row, result, catalog, omission)
        audit.append(fields)
        if pick is None:
            continue
        donor = catalog[pick["donor"]]
        f = pick["fit"]
        if not fields["tied"]:
            proposal = {
                **job,
                "kage": f["kage"],
                "deps": {**job["deps"], **donor["deps"]},
            }
            proposal = reachable(proposal)
            if any(
                x != y
                for i, (x, y) in enumerate(
                    zip(job["kage"].split("$"), proposal["kage"].split("$"))
                )
                if i != pick["slot"]
            ):
                raise ValueError("unrelated component moved")
            changes.append(
                {
                    **proposal,
                    "before_kage": job["kage"],
                    "audit": fields,
                    "quality": f["quality"],
                }
            )
            replay.append(({**proposal, "replay": True}, f))
        if not synthetic or fields["match"] is False or fields["tied"]:
            cards.append(
                {
                    **fields,
                    "synthetic": synthetic,
                    "reference": result["reference"],
                    "image": f["image"],
                    "original": result["original"],
                    "box": pick["rect"],
                    "kage": f["kage"],
                    "before_kage": job["kage"],
                }
            )
    for (_, f), test in zip(replay, draw(args, [j for j, _ in replay])):
        if (
            test["original"] != f["image"]
            or test["image256"] != f["image256"]
            or test["before"] != f["quality"]
        ):
            raise ValueError("cannot replay " + test["id"])
    prefix = "omitted-" if synthetic else ""
    save(args.out / (prefix + "changes.jsonl"), changes)
    with (args.out / (prefix + "audit.tsv")).open("w", newline="") as out:
        writer = csv.DictWriter(
            out,
            fieldnames=list(dict.fromkeys(k for row in audit for k in row)),
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerows(audit)
    summary = summarize(audit)
    summary["replayed"] = len(replay)
    if synthetic:
        summary.pop("wrong_to_correct")
        summary.pop("correct_to_wrong")
    return summary, cards


def report(args, db, rows, catalog, jobs, examples):
    natural, cards = measure(
        args,
        db,
        rows,
        catalog,
        [(j, None) for j in jobs],
        read_cases(args.out / "scan.jsonl"),
    )
    simulated, errors = measure(
        args, db, rows, catalog, examples, read_cases(args.out / "controls.jsonl"), True
    )
    summary = {
        "catalog": len(catalog),
        "baseline": len(rows),
        "natural": natural,
        "omitted": simulated,
    }
    print(json.dumps(summary), flush=True)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    cards.sort(
        key=lambda r: (r["tied"], not r["prior_kept"], not r["comparable"], r["id"])
    )
    template = Path(__file__).with_name("crown_missing.html").read_text()
    payload = json.dumps(
        {"summary": summary, "cards": cards + errors},
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    (args.out / "index.html").write_text(template.replace("{{results}}", payload))


def main():
    args = cli()
    if args.out.resolve() in {
        p.resolve()
        for p in (args.baseline, args.usage, args.strokes, args.strokes / "second")
    }:
        raise ValueError("use a separate output directory")
    args.out.mkdir(parents=True, exist_ok=True)
    db, excluded, rows = frozen(args)
    try:
        catalog = dictionary(db, excluded)
        (args.out / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False))
        jobs = list(job_set(args, rows))
        examples = list(ablations(db, rows, jobs))
        print(
            len(catalog),
            "placements,",
            len(jobs),
            "drafts,",
            len(examples),
            "omission controls",
            flush=True,
        )
        scan(args, rows)
        save(args.out / "controls.jsonl", run(args, [j for j, _ in examples]))
        report(args, db, rows, catalog, jobs, examples)
    finally:
        db.close()


if __name__ == "__main__":
    main()
