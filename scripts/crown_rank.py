"""Controlled joint re-ranking of missing, additional and displaced strokes."""

import csv
import json
from collections import Counter
from pathlib import Path

from crown_missing import (
    ablations,
    cli,
    code,
    dictionary,
    draw,
    frozen,
    identity,
    job_set,
    reachable,
    read_cases,
    run,
    save,
    select,
)
from crown_report import holds
from crown_search import part, unwrap
from crown_usage import unicode_base


def load(args, verify=False):
    if args.out.resolve() in {
        d.resolve()
        for d in [
            args.previous,
            args.baseline,
            args.strokes,
            args.strokes / "second",
            args.usage,
        ]
    }:
        raise ValueError("Use an independent output directory")
    args.out.mkdir(parents=True, exist_ok=True)
    db, excluded, rows = frozen(args)
    catalog = json.loads((args.previous / "catalog.json").read_text())
    if verify and catalog != dictionary(db, excluded):
        raise ValueError("dictionary differs from the preceding benchmark")
    (args.out / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False))
    return db, rows, list(job_set(args, rows)), catalog


def batch(args, name, jobs, rank=True):
    print(name, len(jobs), flush=True)
    results = run(args, jobs, rank=rank)
    save(args.out / (name + ".jsonl"), results)
    return results


def parallel_stroke(raw):
    """Copy a direct stroke toward the interior on its shorter axis."""
    fields = raw.split(":")
    xy = [float(q) for q in fields[3:]]
    axes = (xy[0::2], xy[1::2])
    axis = min(range(2), key=lambda k: max(axes[k]) - min(axes[k]))
    lo, hi = min(axes[axis]), max(axes[axis])
    offset = 1 if (lo + hi) < 200 else -1
    room = 195 - hi if offset > 0 else lo - 5
    shift = offset * max(0, min(32, int(room)))
    if abs(shift) < 14:
        return None
    for k in range(axis, len(xy), 2):
        fields[3 + k] = f"{xy[k] + shift:g}"
    return ":".join(fields)


def insert(job, key):
    entries = job["kage"].split("$")
    slot = key["slot"]
    fields = entries[slot].split(":")
    strokes = unwrap(job["deps"][fields[7]], job["deps"]).split("$")
    for n in range(len(strokes)):
        j = (key["removed"] + n) % len(strokes)
        new = parallel_stroke(strokes[j])
        if new and new not in strokes:
            break
    else:
        return None
    fields[7] = "local-added"
    if fields[7] in job["deps"]:
        raise ValueError("local name in use")
    entries[slot] = ":".join(fields)
    return {
        **job,
        "kage": "$".join(entries),
        "deps": {**job["deps"], fields[7]: "$".join([*strokes, new])},
    }, {**key, "copied": j}


def swap(job, key, trial, catalog):
    # Candidates are ordered solely by shape similarity to the unaltered
    # component in isolation. The source image is not used to choose the swap.
    for slot in trial["search"]["slots"]:
        if slot["slot"] != key["slot"]:
            continue
        for swap in slot["swaps"]:
            donor = catalog[swap["index"]]
            if code(donor) == key["code"]:
                continue
            if any(
                n in job["deps"] and job["deps"][n] != r
                for n, r in donor["deps"].items()
            ):
                continue
            candidate = {
                **job,
                "kage": swap["kage"],
                "deps": {**job["deps"], **donor["deps"]},
            }
            return candidate, {**key, "substitute": donor["name"]}
    return None


def controls(db, rows, jobs, catalog, natural):
    pool = {job["id"]: job for job in jobs}
    scans = {r["id"]: r for r in natural}
    samples = {"omit": list(ablations(db, rows, jobs)), "add": [], "swap": []}
    for altered, key in samples["omit"]:
        job = pool[altered["id"]]
        if extra := insert(job, key):
            samples["add"].append(extra)
        if other := swap(job, key, scans[job["id"]], catalog):
            samples["swap"].append(other)
    return samples


def previous(args, group, *, directory=None):
    return read_cases(
        {
            "natural": args.previous / "scan.jsonl",
            "omit": args.previous / "controls.jsonl",
        }.get(group, (directory or args.out) / (group + "-prior.jsonl"))
    )


def rank(args, group, jobs, old):
    if [job["id"] for job in jobs] != [t["id"] for t in old]:
        raise ValueError("prior order differs")
    prepared = []
    for job, r in zip(jobs, old):
        seeds = [
            {
                "slot": t["slot"],
                "index": t["donor"],
                "entry": t["fit"]["kage"].split("$")[t["slot"]],
            }
            for t in r["search"]["trials"]
            if "fit" in t
        ]
        prepared.append({**job, "seeds": seeds})
    trials = batch(args, group, prepared)
    for r, t in zip(old, trials):
        if any(t[k] != r[k] for k in ("original", "reference", "before")):
            raise ValueError("cannot reproduce previous input " + r["id"])
    return trials


def generate(args, db, rows, jobs, catalog):
    scans = rank(args, "natural", jobs, previous(args, "natural"))
    for t in scans:
        f = rows[t["id"]]["fit"]
        if (f["reference"], f["image"], f["quality"]) != (
            t["reference"],
            t["original"],
            t["before"],
        ):
            raise ValueError("baseline changed for " + t["id"])
    tests = controls(db, rows, jobs, catalog, scans)
    for group, pairs in tests.items():
        inputs = [j for j, _ in pairs]
        if group != "omit":
            batch(args, group + "-prior", inputs, False)
        rank(args, group, inputs, previous(args, group))


def structural_errors(f):
    return {**f["links"], **f["topology"]}


def intact(original, fit):
    prior = structural_errors(original)
    return fit["safe"] and all(v <= prior[k] for k, v in structural_errors(fit).items())


def distant(f):
    return f["residual"]["missing"] + f["residual"]["excess"]


def penalty(f):
    diff = f["residual"]
    return (
        distant(f) / 10000
        + diff["runs"] / 3200
        + sum(structural_errors(f).values()) / 100
    )


def choose(
    search, catalog, joint, *, wide=True, rerank=True, corresponding=None, margin=0.005
):
    """The selector sees the fits, never the label, ID or kind of control."""
    leaders = {}
    fallback = {}
    rejected = Counter()
    for slot in search["slots"]:
        original = search["original"]
        current = slot["control"]
        controls = (original, current, *slot.get("extra_controls", ()))
        idx = slot["slot"]
        old = unicode_base(part(current["kage"].split("$")[idx]))
        for trial in slot["trials"]:
            if not wide and trial.get("wide_only"):
                continue
            f = trial.get("fit")
            family = code(catalog[trial["index"]])
            if not f or family == old:
                continue
            gains = [f[k] - max(c[k] for c in controls) for k in ("iou", "high")]
            if min(gains) < 0.003:
                rejected["gain"] += 1
                continue
            score = sum(gains) / 2
            pool = leaders
            if joint:
                if not intact(original, f):
                    rejected["structure"] += 1
                    continue
                if f["support"] < 0.75:
                    # Previous +1 fits have independent stroke correspondence
                    # and exact (undilated) ink support. Use these only if no
                    # candidate passes the stricter proximity test.
                    if (
                        not trial.get("previous")
                        or not corresponding
                        or (idx, trial["index"], f["kage"]) not in corresponding
                    ):
                        rejected["support"] += 1
                        continue
                    pool = fallback
                if distant(f) > distant(original):
                    rejected["distant"] += 1
                    continue
                if rerank:
                    score += min(map(penalty, controls)) - penalty(f)
                if score < 0.003:
                    rejected["residual"] += 1
                    continue
            key = (idx, family)
            if key not in pool or score > pool[key]["score"]:
                pool[key] = {
                    "fallback": pool is fallback,
                    **trial,
                    "slot": idx,
                    "code": family,
                    "score": score,
                    "delta": trial["count"] - slot["count"],
                }
    ranked = sorted((leaders or fallback).values(), key=lambda t: -t["score"])
    if not ranked:
        return None, (rejected.most_common(1)[0][0] if rejected else "no fit")
    if len(ranked) > 1 and ranked[0]["score"] - ranked[1]["score"] < margin:
        return None, "tie"
    return ranked[0], "pick"


def prior_pick(search, catalog):
    best, tied = select(search["trials"], catalog)
    if tied or not best:
        return None
    return {"code": code(catalog[best["donor"]]), "slot": best["slot"], "delta": 1}


def result(pick, original, truth, key):
    if not pick:
        return "hold"
    side = pick["slot"] - 1
    if key:
        return (
            "match"
            if side + 1 == key["slot"] and pick["code"] == key["code"]
            else "wrong"
        )
    if not truth:
        return "unknown"
    if pick["code"] == original[side]:
        return "variant"
    if original[side] == truth[side]:
        return "damage"
    return "match" if truth[side] == pick["code"] else "wrong"


STEPS = {"omit": 1, "add": -1, "swap": 0}
METHODS = ("previous", "narrow", "iou", "guarded", "uniform", "joint")


def diagnose(search, catalog, families, idx, expected, pick):
    """First stage at which recovery of a known slot failed. Evaluation only."""
    slot = next((s for s in search["slots"] if s["slot"] == idx), None)
    if not slot:
        return "no_slot"
    if (expected, slot["role"]) not in families:
        return "no_family"
    matches = [t for t in slot["trials"] if code(catalog[t["index"]]) == expected]
    if not matches:
        return "no_retrieval"
    if not any("fit" in t for t in matches):
        return "no_fit"
    if not pick or (pick["slot"], pick["code"]) != (idx, expected):
        return "not_selected"
    return "match"


def correspondences(old):
    return {
        (t["slot"], t["donor"], t["fit"]["kage"])
        for t in old["search"]["trials"]
        if "fit" in t and min(t["support"], default=0) >= 0.50
    }


def assess(db, row, group, key, trial, old, catalog, families):
    search = trial["search"]
    picks = {"previous": prior_pick(old["search"], catalog)}
    corresponding = correspondences(old)
    picks["narrow"], _ = choose(
        search, catalog, True, wide=False, corresponding=corresponding
    )
    picks["iou"], _ = choose(search, catalog, False)
    picks["guarded"], _ = choose(
        search, catalog, True, rerank=False, corresponding=corresponding
    )
    picks["uniform"], _ = choose(search, catalog, True)
    picks["joint"], reason = choose(search, catalog, True, corresponding=corresponding)
    return evaluate(db, row, group, key, trial, catalog, families, picks, reason)


def evaluate(db, row, group, key, trial, catalog, families, picks, reason):
    # Labels are first used here, after ranking.
    search = trial["search"]
    prior = [unicode_base(name) for name in row["parts"][1:]]
    truth = None if key else identity(db, row)
    fields = {
        "id": row["id"],
        "cp": row["cp"],
        "group": group,
        "corpus": row["group"],
        "prior_held": bool(holds(row)),
        "searchable": bool(search["slots"]),
        "comparable": bool(truth),
        "prior_match": bool(truth and prior == truth),
        "reason": reason,
        "changed": bool(picks["joint"]),
    }
    if key:
        fields.update(key)
        wanted = {key["slot"]: key["code"]}
        fields["visible"] = trial["original"] != row["fit"]["image"]
        if "narrow" in picks:
            fields["narrow_pool"] = any(
                slot["slot"] == key["slot"]
                and not t.get("wide_only")
                and code(catalog[t["index"]]) == key["code"]
                for slot in search["slots"]
                for t in slot["trials"]
            )
    else:
        wanted = {
            i: new
            for i, (old_code, new) in enumerate(zip(prior, truth or []), 1)
            if old_code != new
        }
    for idx, expected in wanted.items():
        stage = diagnose(search, catalog, families, idx, expected, picks["joint"])
        fields[f"slot{idx}_wanted"] = expected
        fields[f"slot{idx}_stage"] = stage
        if key:
            fields["in_pool"] = stage in {"no_fit", "not_selected", "match"}
    for method, p in picks.items():
        status = result(p, prior, truth, key)
        fields[method] = status
        if not p:
            continue
        i = p["slot"]
        fields[method + "_choice"] = f"{i}/{p['code']}"
        if key:
            fields[method + "_restored"] = (
                status == "match" and p["delta"] == STEPS[group]
            )
        if truth:
            after = prior.copy()
            after[i - 1] = p["code"]
            fields[method + "_pair"] = after == truth
        if "fit" in p:
            fields[method + "_errors"] = not intact(search["original"], p["fit"])
    p = picks["joint"]
    if p:
        idx = p["slot"]
        slot = next(s for s in search["slots"] if s["slot"] == idx)
        donor = catalog[p["index"]]
        f = p["fit"]
        before = search["original"]
        fields.update(
            fallback=p["fallback"],
            changed_slot=idx,
            role=slot["role"],
            from_part=key.get("substitute", row["parts"][idx])
            if key and idx == key["slot"]
            else row["parts"][idx],
            to_part=donor["name"],
            expected=key["code"] if key else truth[idx - 1] if truth else None,
            host=donor["parent"],
            hosts=donor["support"],
            delta=p["delta"],
            score=p["score"],
            support=f["support"],
            before=before["iou"],
            control=slot["control"]["iou"],
            after=f["iou"],
            before256=before["high"],
            control256=slot["control"]["high"],
            after256=f["high"],
        )
        if fields["expected"]:
            wanted_idx = key["slot"] if key else idx
            fields["stage"] = fields.get(f"slot{wanted_idx}_stage")
        for k, value in f["residual"].items():
            fields["before_" + k] = before["residual"][k]
            fields["after_" + k] = value
    return fields, p


def summary(records, synthetic, methods=METHODS):
    overall = {
        "total": len(records),
        "searchable": sum(r["searchable"] for r in records),
    }
    if synthetic:
        for key in ("in_pool", "narrow_pool", "visible"):
            if key != "narrow_pool" or "narrow" in methods:
                overall[key] = sum(r[key] for r in records)
    else:
        for key in ("comparable", "prior_match"):
            overall[key] = sum(r[key] and r["searchable"] for r in records)
    overall["stages"] = dict(
        Counter(
            r[k]
            for r in records
            if synthetic or r["searchable"]
            for k in ("slot1_stage", "slot2_stage")
            if k in r
        )
    )
    for m in methods:
        counts = Counter(r[m] for r in records)
        metrics = {
            k: counts[k]
            for k in ("match", "wrong", "damage", "variant", "unknown", "hold")
        }
        metrics["picks"] = len(records) - counts["hold"]
        if m != "previous":
            metrics["errors"] = sum(bool(r.get(m + "_errors")) for r in records)
        if synthetic:
            metrics["restored"] = sum(bool(r.get(m + "_restored")) for r in records)
        else:
            metrics["corrected"] = sum(
                not r["prior_match"] and bool(r.get(m + "_pair")) for r in records
            )
            metrics["broken"] = sum(
                r["prior_match"] and r.get(m + "_pair") is False for r in records
            )
        overall[m] = metrics
    overall["fallback"] = sum(bool(r.get("fallback")) for r in records)
    overall["joint_reasons"] = dict(Counter(r["reason"] for r in records))
    return overall


def proposal(job, p, catalog):
    item = catalog[p["index"]]
    before = job["kage"].split("$")
    after = p["fit"]["kage"].split("$")
    if (
        len(before) != len(after)
        or any(a != b for j, (a, b) in enumerate(zip(before, after)) if j != p["slot"])
        or part(after[p["slot"]]) != item["name"]
    ):
        raise ValueError("unexpected component change")
    deps = reachable(job)["deps"]
    if any(n in deps and deps[n] != raw for n, raw in item["deps"].items()):
        raise ValueError("conflicting component definitions")
    return reachable(
        {**job, "kage": p["fit"]["kage"], "deps": {**deps, **item["deps"]}}
    )


def measure(
    args,
    db,
    rows,
    group,
    pairs,
    raw,
    catalog,
    *,
    assessor=assess,
    methods=METHODS,
    prior_dir=None,
    families=None,
):
    priors = previous(args, group, directory=prior_dir)
    if [j["id"] for j, k in pairs] != [t["id"] for t in raw] or [
        t["id"] for t in raw
    ] != [t["id"] for t in priors]:
        raise ValueError("incomplete comparison")
    if families is None:
        families = {(code(t), t["role"]) for t in catalog}
    records = []
    selected = []
    cards = []
    examples = 0
    for (job, key), trial, old in zip(pairs, raw, priors):
        row = rows[job["id"]]
        fields, p = assessor(db, row, group, key, trial, old, catalog, families)
        records.append(fields)
        if not p:
            continue
        next_job = proposal(job, p, catalog)
        f = p["fit"]
        selected.append((next_job, fields, f))
        if (
            not key
            or fields["joint"] != "match"
            or (examples < 3 and fields.get("base") != "match")
        ):
            cards.append(
                {
                    **fields,
                    "reference": trial["reference"],
                    "input": trial["original"],
                    "image": f["image"],
                }
            )
            if fields["joint"] == "match":
                examples += 1
    checks = (
        draw(args, [{**j, "replay": True} for j, _, _ in selected]) if selected else []
    )
    for (_, _, f), check in zip(selected, checks):
        q = check["before"]
        if (
            check["original"],
            check["image256"],
            q["iou"],
            q["connectivity"],
            q["topology"],
        ) != (f["image"], f["image256"], f["iou"], f["links"], f["topology"]):
            raise ValueError("replay differs for " + check["id"])
    save(
        args.out / (group + "-changes.jsonl"),
        ({**j, "audit": a} for j, a, f in selected),
    )
    with (args.out / (group + "-audit.tsv")).open("w", newline="") as out:
        writer = csv.DictWriter(
            out,
            fieldnames=list(dict.fromkeys(k for r in records for k in r)),
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerows(records)
    stats = summary(records, group != "natural", methods)
    stats["replayed"] = len(checks)
    return stats, cards


def report(args, db, rows, jobs, catalog):
    natural = read_cases(args.out / "natural.jsonl")
    groups = {
        "natural": [(j, None) for j in jobs],
        **controls(db, rows, jobs, catalog, natural),
    }
    totals = {}
    cards = []
    for group, pairs in groups.items():
        raw = (
            natural if group == "natural" else read_cases(args.out / (group + ".jsonl"))
        )
        totals[group], examples = measure(args, db, rows, group, pairs, raw, catalog)
        cards.extend(examples)
        print(group, totals[group]["joint"], flush=True)
    (args.out / "summary.json").write_text(
        json.dumps(totals, ensure_ascii=False, indent=2) + "\n"
    )
    template = Path(__file__).with_suffix(".html").read_text()
    data = json.dumps({"stats": totals, "cards": cards}, ensure_ascii=False).replace(
        "<", "\\u003c"
    )
    (args.out / "index.html").write_text(template.replace("__REPORT__", data))


def main():
    args = cli(ranking=True)
    db, rows, jobs, catalog = load(args, verify=True)
    generate(args, db, rows, jobs, catalog)
    report(args, db, rows, jobs, catalog)


if __name__ == "__main__":
    main()
