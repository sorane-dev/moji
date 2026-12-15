"""Measure replacing direct strokes in an existing GJ catalog with reusable references."""

import argparse
import csv
import json
import subprocess
from collections import Counter
from pathlib import Path

from build_part_usage import digest
from crown_compare import catalog_jobs, paint, unique
from crown_missing import reachable, read_cases, save
from crown_oracle import warnings
from crown_residual import write
from crown_search import part
from crown_strokes import fonts
from crown_usage import unicode_base


def cli(parser=None):
    p = parser or argparse.ArgumentParser(description=__doc__)
    for name in ("catalog", "dictionary", "subset", "index", "fonts", "bin", "out"):
        p.add_argument("--" + name, required=True, type=Path)
    args = p.parse_args()
    args.fitter = args.bin / "crown_fit"
    if any(
        p.resolve().parent == args.out.resolve()
        for p in (args.catalog, args.dictionary, args.subset, args.index)
    ):
        raise ValueError("choose an independent output directory")
    args.out.mkdir(exist_ok=True, parents=True)
    return args


def locked(item):
    return "mincho-v5-review" in item["source_reference"].split("+") or item[
        "reviewer_status"
    ] not in ("high_confidence", "needs_review")


def library(doc, rows):
    deps = doc["dependencies"].copy()
    original = {
        part(e) for item in doc["items"] for e in item["kage"].split("$") if part(e)
    }
    blocked = set()
    names = sorted(original)
    for d in rows:
        if not d["eligible"] or d["name"] in original:
            continue
        if any(n in deps and deps[n] != v for n, v in d["deps"].items()):
            blocked.add(d["name"])
            continue
        deps.update(d["deps"])
        names.append(d["name"])
    return {"names": list(dict.fromkeys(names)), "deps": deps}, original, blocked


def prepare(args):
    doc = json.loads(args.catalog.read_text())
    with args.index.open() as f:
        index = {
            r["kage"]: r for r in csv.DictReader(f, delimiter="\t") if r["src"] == "1"
        }
    phase, jobs = catalog_jobs(args.catalog, index)
    protected = {i["glyphwiki_name"] for i in doc["items"] if locked(i)}
    lib, original, blocked = library(doc, json.loads(args.dictionary.read_text()))
    (args.out / "library.json").write_text(json.dumps(lib))
    cohort = set(unique(read_cases(args.subset))) & {j["id"] for j in jobs}
    return {
        "jobs": jobs,
        "protected": protected,
        "lib": lib,
        "original": original,
        "cohort": cohort,
        "blocked": blocked,
        "phase": phase,
    }


def prefer_replayed(hits):
    """Resolve a precise position before considering noisier deformations.
    Apply only after removing any withheld family from the pool."""
    exact = {tuple(h["indices"]) for h in hits if h.get("replayed")}
    return [h for h in hits if not h.get("joint") or tuple(h["indices"]) not in exact]


def run(args, mode, jobs):
    flags = []
    if mode in ("locate", "scan"):
        if mode == "scan" and getattr(args, "probe_stretch", False):
            flags.append("--probe-stretch")
        elif getattr(args, "noisy_all", False):
            flags.append("--noisy-all")
        elif getattr(args, "noisy_stretch", False):
            flags.append("--noisy-stretch")
        elif getattr(args, "recover_stretch", False):
            flags.append("--recover-stretch")
    result = subprocess.run(
        [
            args.bin / "gj_reuse",
            mode,
            args.out / "library.json",
            *([list(fonts(args.fonts))[1]] if mode in ("scan", "measure") else []),
            *flags,
        ],
        input="".join(
            json.dumps(
                {
                    k: j[k]
                    for k in ("id", "gid", "kage", "region", "focus", "targets")
                    if k in j
                }
            )
            + "\n"
            for j in jobs
        ),
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    rows = [json.loads(x) for x in result.stdout.splitlines()]
    if [j["id"] for j in jobs] != [r["id"] for r in rows]:
        raise ValueError("renderer order changed")
    return rows


def scan(args, data):
    jobs = [j for j in data["jobs"] if j["id"] not in data["protected"]]
    matches = run(args, "scan", jobs)
    save(args.out / "search.jsonl", matches)
    print(
        "inputs",
        len(jobs),
        "templates",
        len(data["lib"]["names"]),
        "blocked",
        sorted(data["blocked"]),
    )
    print(
        "matched",
        sum(bool(r["trials"]) for r in matches),
        "candidates",
        sum(len(r["trials"]) for r in matches),
        flush=True,
    )
    return matches


def replace(job, trial, arm, lib):
    fields = job["kage"].split("$")
    first = trial["first"]
    indices = trial.get("indices", list(range(first, first + trial["count"])))
    entry = trial[arm]
    if (
        not indices
        or first != indices[0]
        or len(indices) != trial["count"]
        or indices != sorted(set(indices))
        or not 0 <= first <= indices[-1] < len(fields)
        or trial["count"] < 3
        or "$" in entry
        or any(part(fields[i]) for i in indices)
        or any(e.startswith("0:") for e in fields[first : indices[-1] + 1])
        or part(entry) != trial["name"]
        or not part(entry)
    ):
        raise ValueError("unsafe replacement")
    for i in reversed(indices[1:]):
        del fields[i]
    fields[first] = entry
    return reachable({**job, "kage": "$".join(fields), "deps": lib["deps"]})


def measurements(args, jobs):
    images = paint(args, jobs, args.fitter, cross=False)
    extra = run(args, "measure", jobs)
    for row, detail in zip(images, extra):
        detail.pop("id")
        row["result"].update(detail)
    return images


def batch(data, matches):
    jobs = unique(data["jobs"])
    if [r["id"] for r in matches] != [n for n in jobs if n not in data["protected"]]:
        raise ValueError("catalog or approval list changed")
    for r in matches:
        if not r["trials"]:
            continue
        job = jobs[r["id"]]
        yield job, None
        seen = set()
        for t in r["trials"]:
            for arm in ("seed", "fit", "balanced"):
                if arm not in t:
                    continue
                p = replace(job, t, arm, data["lib"])
                if p["kage"] not in seen:
                    seen.add(p["kage"])
                    yield p, {**t, "arm": arm}


def measure(args, data, matches):
    cases = list(batch(data, matches))
    print("rendering", len(cases), flush=True)
    rows = measurements(args, [j for j, t in cases])
    for (job, t), r in zip(cases, rows):
        if (
            t
            and abs(
                r["result"]["iou"]
                - t[
                    {"seed": "initial", "fit": "iou", "balanced": "balanced_iou"}[
                        t["arm"]
                    ]
                ]
            )
            > 1e-6
        ):
            raise ValueError("score changed in full replay " + job["id"])
    save(args.out / "renders.jsonl", rows)
    return rows


STAGES = ("seed", "fit", "balanced")
SIZES = ("iou", "high", "small")
STATUS = ("abstain", "needs_review", "high_confidence")


def family(name):
    return unicode_base(name) or name.split("@")[0]


def distinct(winner, others):
    return all(
        family(t["name"]) == family(winner["name"]) or t["rms"] > winner["rms"] + 0.5
        for t in others
    )


def controls(rows):
    records = []
    for r in rows:
        for c in r["controls"]:
            rec = {"id": r["id"], "position": c["position"], "expected": c["expected"]}
            for mode in ("flat", "jitter"):
                hits = c[mode]
                status = "miss"
                if hits:
                    status = (
                        "match"
                        if family(hits[0]["name"]) == family(c["expected"])
                        else "wrong"
                    )
                    rec[mode + "_first"] = hits[0]["name"]
                rec[mode + "_raw"] = status
                rec[mode] = (
                    status if not hits or distinct(hits[0], hits) else "ambiguous"
                )
            records.append(rec)
    return records


def regressions(test, base):
    # 'roles' is only meaningful in the old three-component experiment.
    issues = [k for k in warnings(test, base) if k != "roles"]
    issues.extend(k for k in SIZES if test[k] < base[k])
    issues.extend(k for k in ("landmarks", "counter_error") if test[k] > base[k])
    issues.extend(k for k, v in test["cross"].items() if v > base["cross"][k])
    if test["strokes"] != base["strokes"]:
        issues.append("stroke_count")
    if STATUS.index(test["status"]) < STATUS.index(base["status"]):
        issues.append("status")
    return issues


def members(trial):
    if "indices" in trial:
        return frozenset(trial["indices"])
    return frozenset(range(trial["first"], trial["first"] + trial["count"]))


def choose(candidates, geometry):
    if not candidates:
        return "quality", []
    # Treat different segmentations of the same ink as unresolved, even when
    # the components have different stroke counts and no geometric tie.
    groups = {}
    for c in candidates:
        t = c["trial"]
        groups.setdefault((members(t), family(t["name"])), c)
    choices = list(groups.values())
    for t in groups:
        for u in groups:
            if t != u and t[0] & u[0]:
                return "overlap", choices
    for c in choices:
        w = c["trial"]
        if not distinct(
            w,
            [x for x in geometry if members(x) == members(w)],
        ):
            return "ambiguous", choices
    return "candidate", choices[:1]


def classify(data, matches, rows):
    by_id = unique(matches)
    cases = list(batch(data, matches))
    if len(cases) != len(rows):
        raise ValueError("incomplete renders")
    cards = {}
    for (job, t), r in zip(cases, rows):
        n = job["id"]
        f = r["result"]
        if r["id"] != n or f["kage"] != job["kage"]:
            raise ValueError("different serialized glyph")
        if t is None:
            cards[n] = {
                "base": f,
                "reference": r["reference"],
                "job": job,
                "trials": [],
            }
            continue
        card = cards[n]
        if card["reference"] != r["reference"]:
            raise ValueError("changed reference")
        b = card["base"]
        score = min(f["iou"] - b["iou"], f["high"] - b["high"])
        item = {
            "trial": t,
            "job": job,
            "fit": f,
            "issues": regressions(f, b),
            "score": score,
        }
        card["trials"].append(item)
    for n, card in cards.items():
        options = card["trials"]
        options.sort(
            key=lambda c: (-c["score"], -c["trial"]["count"], c["trial"]["rms"])
        )
        for arm in STAGES:
            pool = [
                c
                for c in options
                if not c["issues"]
                and STAGES.index(c["trial"]["arm"]) <= STAGES.index(arm)
            ]
            status, choices = choose(pool, by_id[n]["geometry"])
            card[arm] = status
            if arm == "balanced":
                card["choices"] = choices
    return cards


def selected(cards):
    return [
        card["choices"][0] for card in cards.values() if card["balanced"] == "candidate"
    ]


def verify(args, data, cards):
    picks = selected(cards)
    outputs = []
    for c in picks:
        job = c["job"]
        if job["id"] in data["protected"] or job["deps"] != reachable(job)["deps"]:
            raise ValueError("inconsistent output")
        outputs.append(job)
    # Round trip the exact export with its minimal per-glyph dependencies.
    path = args.out / "proposals.jsonl"
    staging = args.out / "pending.jsonl"
    save(staging, outputs)
    restored = read_cases(staging)
    if restored != outputs:
        raise ValueError("serialization changed")
    if outputs:
        for c, r in zip(picks, measurements(args, restored)):
            if c["fit"] != r["result"] or cards[r["id"]]["reference"] != r["reference"]:
                raise ValueError("replay changed")
    staging.replace(path)
    return len(picks)


def stats(args, data, matches, cards, ctrl):
    summary = {
        "phase": data["phase"],
        "inputs": {
            key: digest(getattr(args, key))
            for key in ("catalog", "dictionary", "subset", "index")
        },
        "binaries": {
            name: digest(args.bin / name) for name in ("gj_reuse", "crown_fit")
        },
        "names": len(data["lib"]["names"]),
        "blocked": sorted(data["blocked"]),
        "controls": {
            k: dict(Counter(x[k] for x in ctrl))
            for k in ("flat_raw", "flat", "jitter_raw", "jitter")
        },
    }
    audit = []
    for job in data["jobs"]:
        n = job["id"]
        entry = {"id": n, "crown": n in data["cohort"]}
        for arm in STAGES:
            entry[arm] = (
                cards[n][arm]
                if n in cards
                else "protected"
                if n in data["protected"]
                else "no_match"
            )
        if n in cards:
            card = cards[n]
            if "prior" in card:
                entry.update(prior=card["prior"], reason=card["reason"])
            entry["tested"] = len(card["trials"])
            entry["choices"] = " ".join(c["trial"]["name"] for c in card["choices"])
            for arm in STAGES:
                pool = [
                    c
                    for c in card["trials"]
                    if STAGES.index(c["trial"]["arm"]) <= STAGES.index(arm)
                ]
                for count in (1, 2, 3):
                    entry[arm + str(count)] = any(
                        not set(SIZES[:count]) & set(c["issues"]) for c in pool
                    )
            if card["choices"]:
                c = card["choices"][0]
                for k in SIZES:
                    entry["old_" + k] = card["base"][k]
                    entry["new_" + k] = c["fit"][k]
                for k in ("first", "count", "arm", "rms"):
                    entry[k] = c["trial"][k]
        audit.append(entry)
    write(args.out / "audit.tsv", audit)
    for scope in ("all", "crown"):
        group = [a for a in audit if scope == "all" or a["crown"]]
        summary[scope] = {
            arm: dict(Counter(x[arm] for x in group))
            | {"sizes": [sum(x.get(arm + str(i), 0) for x in group) for i in (1, 2, 3)]}
            for arm in STAGES
        }
    picks = selected(cards)
    summary["hits"] = sum(r["hits"] for r in matches)
    summary["tested"] = sum(len(r["trials"]) for r in matches)
    summary["positions"] = sum(len(c["trials"]) for c in cards.values())
    summary["direct_strokes"] = sum(c["trial"]["count"] for c in picks)
    summary["already_used"] = sum(c["trial"]["name"] in data["original"] for c in picks)
    summary["replayed"] = verify(args, data, cards)
    write(args.out / "controls.tsv", ctrl)
    return summary


def gallery(args, data, cards, summary, additional=()):
    jobs = []
    displays = []

    def tile(f):
        return {k: f[k] for k in (*SIZES, "image", "image256")}

    for n, card in [*cards.items(), *additional]:
        if not card["choices"]:
            continue
        for c in card["choices"] + card.get("alternatives", []):
            t = c["trial"]
            before = {**card["job"], "region": [t["first"], t["count"]]}
            if "indices" in t:
                before.update(
                    focus=[t["indices"]],
                    region=[t["first"], t["indices"][-1] + 1 - t["first"]],
                )
            jobs.extend(
                [
                    before,
                    {**c["job"], "region": [t["first"], 1]},
                ]
            )
            displays.append(
                {
                    "id": n,
                    "name": t["name"],
                    "count": t["count"],
                    "crown": n in data["cohort"],
                    "status": "alternative"
                    if c in card.get("alternatives", [])
                    else card["balanced"],
                    **(
                        {"reason": card["reason"], "prior": card["prior"]}
                        if "prior" in card
                        else {}
                    ),
                    **({"parents": card["parents"]} if "parents" in card else {}),
                    "ref": card["reference"],
                    "base": tile(card["base"]),
                    "after": tile(c["fit"]),
                    "first": t["first"] + 1,
                    **(
                        {"indices": [i + 1 for i in t["indices"]]}
                        if "indices" in t
                        else {}
                    ),
                    "entry": t[t["arm"]],
                    "gain": c["score"],
                    "inside": t["name"] in data["original"],
                }
            )
    layers = iter(run(args, "layers", jobs))
    for row in displays:
        a, b = next(layers), next(layers)
        row["beforeLayer"] = a
        row["afterLayer"] = b
        row["outside"] = [
            k for k in ("mincho", "gothic") if a[k]["other"] != b[k]["other"]
        ]
    summary["outside"] = dict(
        Counter(
            k
            for row in displays
            if row["status"] == "candidate"
            for k in row["outside"]
        )
    )
    summary["stable"] = sum(
        row["status"] == "candidate" and not row["outside"] for row in displays
    )
    save(args.out / "cards.jsonl", displays)
    displays.sort(
        key=lambda x: (x["status"] != "candidate", not x["crown"], -x["gain"])
    )
    write_gallery(args.out / "index.html", displays)
    if getattr(args, "recover_stretch", False) or getattr(args, "noisy_stretch", False):
        stretched = [c for c in displays if len(c["entry"].split(":")) == 11]
        write_gallery(args.out / "stretch.html", stretched, stretch=True)


def write_gallery(path, displays, *, stretch=False):
    html = Path(__file__).with_suffix(".html").read_text()
    doc = html.replace(
        "__CARDS__", json.dumps(displays, ensure_ascii=False).replace("<", "\\u003c")
    )
    if stretch:
        doc = doc.replace("画から部品へ", "部分伸縮の候補と保留").replace(
            '<option value="all">', '<option value="all" selected>'
        )
    path.write_text(doc)


def finish(args, data, matches, rows, controls_data):
    ctrl = controls(controls_data)
    cards = classify(data, matches, rows)
    summary = stats(args, data, matches, cards, ctrl)
    gallery(args, data, cards, summary)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary["all"], indent=2))


def main():
    args = cli()
    data = prepare(args)
    matches = scan(args, data)
    jobs = [j for j in data["jobs"] if j["id"] not in data["protected"]]
    controls_data = run(args, "controls", jobs)
    save(args.out / "controls.jsonl", controls_data)
    finish(args, data, matches, measure(args, data, matches), controls_data)


if __name__ == "__main__":
    main()
