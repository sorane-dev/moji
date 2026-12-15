"""Compare engines at fixed definitions, then compare definitions at a fixed engine."""

import csv
import json
import subprocess
from contextlib import closing
from pathlib import Path
from statistics import mean

from build_part_usage import digest
from crown_missing import cli, frozen, job_set, reachable, read_cases, save
from crown_oracle import improves, warnings
from crown_strokes import draw, fonts


def unique(rows):
    by_id = {r["id"]: r for r in rows}
    if len(by_id) != len(rows):
        raise ValueError("duplicate glyph")
    return by_id


def previous(jobs, folder, group):
    updates = unique(read_cases(folder / (group + "-changes.jsonl")))
    result = []
    for j in jobs:
        p = updates.pop(j["id"], j)
        if any(p[k] != j[k] for k in ("src", "gid")):
            raise ValueError("changed reference")
        result.append(
            reachable({k: p[k] for k in ("src", "gid", "id", "kage", "deps")})
        )
    if updates:
        raise ValueError("unknown changes")
    return result


def catalog_jobs(path, index):
    doc = json.loads(path.read_text())
    jobs = []
    for item in doc["items"]:
        name = item["glyphwiki_name"]
        row = index[name]
        if row["cp"] != item["provisional_codepoint_hex"] or row["src"] != "1":
            raise ValueError("wrong GJ reference " + name)
        jobs.append(
            reachable(
                {
                    "id": name,
                    "src": 1,
                    "gid": int(row["gid"]),
                    "kage": item["kage"],
                    "deps": doc["dependencies"],
                }
            )
        )
    if len(unique(jobs)) != doc["total_missing_gj"]:
        raise ValueError("catalog size mismatch")
    return doc["generated_phase"], jobs


def paint(args, jobs, binary, *, refine=False, cross=False):
    args.fitter = binary
    rows = draw(args, [{**j, "oracle": {"refine": refine}} for j in jobs], oracle=True)
    if cross:
        proc = subprocess.run(
            [args.cross.resolve(), *fonts(args.fonts)],
            input="".join(json.dumps(j) + "\n" for j in jobs),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode:
            raise ValueError(proc.stderr)
        checks = [json.loads(s) for s in proc.stdout.splitlines()]
        if [r["id"] for r in checks] != [j["id"] for j in jobs]:
            raise ValueError("cross-style population changed")
        for row, check in zip(rows, checks):
            check.pop("id")
            row["result"]["cross"] = check
    return rows


def render(args):
    with (args.data / "index.tsv").open() as f:
        index = {
            r["kage"]: r for r in csv.DictReader(f, delimiter="\t") if r["src"] == "1"
        }
    db, _, rows = frozen(args)
    with closing(db):
        jobs = previous(list(job_set(args, rows)), args.residual_results, "natural")
    fixed = args.fitter
    specs = {
        "binaries": {"fixed": digest(fixed), "cross": digest(args.cross)},
        "catalogs": {},
    }
    for label, path in (("before", args.catalog_before), ("after", args.catalog_after)):
        phase, items = catalog_jobs(path, index)
        specs["catalogs"][label] = {"phase": phase, "sha256": digest(path)}
        save(args.out / (label + ".jsonl"), paint(args, items, fixed, cross=True))
        print(phase, len(items), flush=True)
    save(
        args.out / "trial.jsonl",
        paint(args, [j for j in jobs if j["src"] == 1], fixed, cross=True),
    )
    for label, prog in args.engine:
        if not label.isalnum() or label in {
            *specs["binaries"],
            "trial",
            "selected",
            "before",
            "after",
        }:
            raise ValueError("invalid or duplicate label")
        binary = Path(prog)
        specs["binaries"][label] = digest(binary)
        for refine in [False, True]:
            name = label + ("-refit" if refine else "")
            save(args.out / (name + ".jsonl"), paint(args, jobs, binary, refine=refine))
            print(name, len(jobs), flush=True)
    (args.out / "inputs.json").write_text(json.dumps(specs, indent=2))


def metrics(r):
    return (
        {k: r[k] for k in ("iou", "high")}
        | r["links"]
        | r["topology"]
        | r.get("cross", {})
    )


def aggregate(records):
    cols = [metrics(r) for r in records]
    return {
        "n": len(cols),
        **{
            k: (mean if k in ("iou", "high") else sum)(c[k] for c in cols)
            for k in cols[0]
        },
    }


def validate(a, b, *, fixed=False):
    if a["id"] != b["id"] or a["reference"] != b["reference"]:
        raise ValueError("reference changed")
    if fixed and a["result"]["kage"] != b["result"]["kage"]:
        raise ValueError("definition changed between engines")


def compare(sets, names):
    for name in names:
        for b in sets[1:]:
            validate(sets[0][name], b[name])
    stats = [aggregate(s[n]["result"] for n in names) for s in sets]
    ref = sets[0]
    for s, m in zip(sets[1:], stats[1:]):
        pairs = [(ref[n]["result"], s[n]["result"]) for n in names]
        m["changed"] = sum(x["kage"] != y["kage"] for x, y in pairs)
        m["better"] = sum(improves(y, x) for x, y in pairs)
        m["worse"] = sum(improves(x, y) for x, y in pairs)
        m["better_safe"] = sum(improves(y, x) and not warnings(y, x) for x, y in pairs)
    return stats


def summarize(out):
    from crown_residual import write

    def load(name):
        return unique(read_cases(out / (name + ".jsonl")))

    meta = json.loads((out / "inputs.json").read_text())
    before, after, trial = map(load, ("before", "after", "trial"))
    if before.keys() != after.keys():
        raise ValueError("unpaired catalogs")
    shared = sorted(after.keys() & trial.keys())
    summary = {
        "all": compare([before, after], sorted(before)),
        "overlap": compare([before, after, trial], shared),
        "vs_new": compare([after, trial], shared),
        "only_trial": aggregate(
            trial[n]["result"] for n in trial.keys() - after.keys()
        ),
    }
    write(
        out / "catalog.tsv",
        [
            {
                "id": n,
                **{
                    label + "_" + k: v
                    for label, rows in [
                        ("before", before),
                        ("after", after),
                        ("trial", trial),
                    ]
                    if n in rows
                    for k, v in metrics(rows[n]["result"]).items()
                },
            }
            for n in sorted(after.keys() | trial.keys())
        ],
    )
    baseline = None
    for name in meta["binaries"]:
        if name in ("fixed", "cross"):
            continue
        orig, refit = load(name), load(name + "-refit")
        if baseline is None:
            baseline = orig
        if orig.keys() != refit.keys() or orig.keys() != baseline.keys():
            raise ValueError("unpaired renderers")
        safe = {}
        for n, a in orig.items():
            validate(baseline[n], a, fixed=True)
            b = refit[n]
            validate(a, b)
            x, y = a["result"], b["result"]
            safe[n] = b if improves(y, x) and not warnings(y, x) else a
        summary[name] = compare([orig, refit, safe], sorted(orig))
        if {n for n in orig if n.startswith("jgj-")} != trial.keys():
            raise ValueError("GJ sample changed")
        for n in trial:
            validate(orig[n], trial[n], fixed=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def review(args):

    out = args.out
    meta = json.loads((out / "inputs.json").read_text())
    if (
        digest(args.fitter) != meta["binaries"]["fixed"]
        or digest(args.cross) != meta["binaries"]["cross"]
    ):
        raise ValueError("evaluation binary changed")
    db, _, rows = frozen(args)
    with closing(db):
        jobs = previous(list(job_set(args, rows)), args.selected, "natural")
    selected = unique(paint(args, [j for j in jobs if j["src"] == 0], args.fitter))
    gj = unique(
        paint(args, [j for j in jobs if j["src"] == 1], args.fitter, cross=True)
    )
    selected.update(gj)
    save(out / "selected.jsonl", selected.values())
    gallery(args, meta, selected, gj)


def gallery(args, meta, selected, gj):
    from crown_residual import table
    from crown_search import part

    out = args.out

    def load(key):
        return unique(read_cases(out / (key + ".jsonl")))

    engines = {k: load(k) for k in meta["binaries"] if k not in ("fixed", "cross")}
    old, new, trial = map(load, ("before", "after", "trial"))
    shared = sorted(set(new) & set(gj))
    if trial.keys() != gj.keys() or any(
        x.keys() != selected.keys() for x in engines.values()
    ):
        raise ValueError("different glyph sets")
    stats = compare([new, trial, gj], shared)
    (out / "selected-summary.json").write_text(json.dumps(stats, indent=2))
    print(stats)
    audit = unique(table(args.selected / "natural-audit.tsv"))
    probes = unique(read_cases(args.selected / "natural-trials.jsonl"))
    ids = sorted(
        set(probes) | set(shared),
        key=lambda n: (
            n not in ("jmj-046904", "jmj-046390", "jmj-058561", "jmj-060137"),
            n not in probes,
            n,
        ),
    )
    cards = []
    for n in ids:
        a = audit[n]
        current = selected[n]
        for e in engines.values():
            validate(e[n], current)
        if n in probes and probes[n]["reference"] != current["reference"]:
            raise ValueError("wrong pair reference")

        def tile(label, r):
            return {
                "label": label,
                "image": r["image"],
                "iou": r["iou"],
                "high": r["high"],
                "joins": r["links"]["joins"],
                "breaks": r["links"]["breaks"],
                "parts": [part(t) for t in r["kage"].split("$") if part(t)],
            }

        tiles = [tile(k, arm[n]["result"]) for k, arm in engines.items()]
        label = "今回の案"
        if a["checked"] == "hold":
            label = "配置調整のみ" if a["checked_layout"] == "True" else "保留時の入力"
        tiles.append(tile(label, current["result"]))
        if n in shared:
            tiles.extend(
                [
                    tile(meta["catalogs"][k]["phase"], arm[n]["result"])
                    for k, arm in (("before", old), ("after", new))
                ]
            )
        elif n in probes:
            # Show a leading unselected alternative for visual diagnosis.
            candidates = [
                f
                for t in probes[n]["trials"]
                if t["index"] is not None
                for f in t["fixed"] + t["joint"]
                if f["kage"] != current["result"]["kage"]
                and [part(e) for e in f["kage"].split("$")] != tiles[-1]["parts"]
            ]
            if candidates:
                tiles.append(
                    tile(
                        "比較候補", max(candidates, key=lambda f: f["iou"] + f["high"])
                    )
                )
        cards.append(
            {
                "name": n.replace("jmj-", "MJ").replace("jgj-", "GJ"),
                "reference": current["reference"],
                "tiles": tiles,
                "changed": n in shared
                and old[n]["result"]["kage"] != new[n]["result"]["kage"],
                "same": n in shared,
                "tested": n in probes,
                "status": a["checked"],
                "prior": a["prior"],
                "withheld": a["overlap"] != a["prior"],
                "shared": a["prior_shared"],
            }
        )
    html = Path(__file__).with_suffix(".html").read_text()
    (out / "index.html").write_text(
        html.replace(
            "__CARDS__", json.dumps(cards, ensure_ascii=False).replace("<", "\\u003c")
        )
    )


if __name__ == "__main__":
    args = cli(compare=True)
    args.out.mkdir(parents=True, exist_ok=True)
    render(args)
    print(json.dumps(summarize(args.out), indent=2))
    if args.selected:
        review(args)
