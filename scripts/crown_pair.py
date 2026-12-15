"""Compare one-side and simultaneous placement for ambiguous component boundaries."""

import json
from collections import Counter, defaultdict

from crown_compare import previous
from crown_missing import cli, code, reachable, read_cases, save
from crown_oracle import improves, warnings
from crown_place import original
from crown_residual import agreement, init, labels, natural_status, variants, write
from crown_search import part
from crown_strokes import draw
from crown_usage import unicode_base


def names(kage):
    return list(map(part, kage.split("$")))


def changes(a, b):
    return [i for i, (x, y) in enumerate(zip(names(a), names(b))) if x != y]


def challengers(s, present, catalog, lookup):
    # Include the best old fit from another family and the first two new families, plus at most
    # one alternate drawing per leading family from the eligible dictionary.
    ranked = sorted(
        [t for t in s["trials"] if t.get("fit")],
        key=lambda t: -(t["fit"]["iou"] + t["fit"]["high"]),
    )
    rival = next(
        (
            t["index"]
            for t in ranked
            if code(catalog[t["index"]]) != unicode_base(present)
        ),
        None,
    )
    extra = []
    for i in s["leaders"]:
        family = lookup[s["role"], code(catalog[i])]
        alt = next(
            (k for k in family if catalog[k]["name"] != catalog[i]["name"]), None
        )
        if alt is not None:
            extra.append(alt)
    seen = {present}
    for i in [*s["leaders"], *([rival] if rival is not None else []), *extra]:
        name = catalog[i]["name"]
        if name not in seen:
            seen.add(name)
            yield i


def plans(job, prior, slots, catalog, lookup):
    active = changes(job["kage"], prior["kage"])
    if len(active) > 1 or 0 in active:
        raise ValueError("unexpected prior replacement")
    for s in slots:
        slot = s["slot"]
        if active and slot not in active:
            continue
        current = names(prior["kage"])[slot]
        for i in [None, *challengers(s, current, catalog, lookup)]:
            request = {"slot": slot}
            deps = prior["deps"].copy()
            if i is not None:
                d = catalog[i]
                if any(k in deps and deps[k] != v for k, v in d["deps"].items()):
                    raise ValueError("conflicting definitions")
                request["replacement"] = d["name"]
                deps.update(d["deps"])
            yield {**prior, "deps": deps, "pair": request}, i
            if i is None:
                continue
            # The incumbent's ink can include a stolen stroke. Preserve a
            # second start from the earlier, independent placement when available.
            fit = next(
                (t["fit"] for t in s["trials"] if t["index"] == i and t.get("fit")),
                None,
            )
            if fit:
                entries = prior["kage"].split("$")
                entry = fit["kage"].split("$")[slot]
                if part(entry) != catalog[i]["name"]:
                    raise ValueError("wrong previous seed")
                entries[slot] = entry
                yield (
                    reachable(
                        {
                            **prior,
                            "kage": "$".join(entries),
                            "deps": deps,
                            "pair": {"slot": slot},
                        }
                    ),
                    i,
                )


def active_slots(slots):
    return len(slots) == 2 and all(s["control"]["support"] < 0.75 for s in slots)


def inputs(args, group, pairs, catalog, known):
    jobs = [j for j, _ in pairs]
    prior = previous(jobs, args.residual_results, group)
    probes = read_cases(args.residual_results / (group + "-probe.jsonl"))
    base = list(original(args, group, known))
    lookup = defaultdict(list)
    for i in sorted(known, key=lambda i: (-catalog[i]["support"], i)):
        lookup[catalog[i]["role"], code(catalog[i])].append(i)
    if len(base) != len(jobs) or len(probes) != len(base):
        raise ValueError("incomplete cohort")
    for job, p, old, q in zip(jobs, prior, base, probes):
        if job["id"] != old["id"] or q["reference"] != old["reference"]:
            raise ValueError("changed case")
        if not active_slots(q["search"]["slots"]):
            continue
        slots = variants(old, q, known, catalog)["limited"]["slots"]
        plans_for_case = list(plans(job, p, slots, catalog, lookup))
        signal = [
            {k: s[k] for k in ("slot", "count", "leaders", "wide", "role")}
            for s in slots
        ]
        yield p, signal, plans_for_case, q["reference"]


def search(args, group, pairs, catalog, known):
    batch = list(inputs(args, group, pairs, catalog, known))
    jobs = [job for _, _, plans, _ in batch for job, _ in plans]
    print(group, len(batch), len(jobs), flush=True)
    rows = iter(draw(args, jobs, paired=True))
    results = []
    for p, slots, plans, reference in batch:
        trials = []
        for job, i in plans:
            row = next(rows)
            if reference != row["reference"]:
                raise ValueError("different reference")
            result = row["result"]
            restart = i is not None and "replacement" not in job["pair"]
            if restart:
                result.pop("base")
            trials.append(
                {"slot": job["pair"]["slot"], "index": i, "restart": restart, **result}
            )
        results.append(
            {"id": p["id"], "slots": slots, "trials": trials, "reference": reference}
        )
    save(args.out / (group + "-trials.jsonl"), results)
    return results


def setup(args):
    if args.out.resolve() in {
        args.residual_results.resolve(),
        args.diagnosis.resolve(),
    }:
        raise ValueError("use an independent directory")
    db, _, catalog, groups, known = init(args)
    db.close()
    if (args.out / "catalog.json").read_bytes() != (
        args.residual_results / "catalog.json"
    ).read_bytes():
        raise ValueError("different dictionary")
    return catalog, groups, known


def duplicate(fit):
    """A single stroke is at least half covered by the adjacent part."""
    return max(fit["shared"]) >= 0.5


def flags(test, base, slot=None):
    reasons = warnings(test, base)
    if not improves(test, base):
        reasons.append("gain")
    if duplicate(test):
        reasons.append("shared")
    if test["counter_error"] > base["counter_error"]:
        reasons.append("counter24")
    for position, (a, b) in enumerate(zip(test["support"], base["support"]), 1):
        if a < (0.75 if slot == position else min(0.75, b)):
            reasons.append("support" if slot == position else "neighbor")
    return reasons


def score(fit):
    return (fit["iou"] + fit["high"]) / 2


def decide(row, catalog, joint):
    base = row["trials"][0]["base"]
    if any("base" in t and t["base"] != base for t in row["trials"]):
        raise ValueError("unstable baseline")
    arms = ["fixed", "joint"] if joint else ["fixed"]
    options = [(t, f) for t in row["trials"] for k in arms for f in t[k]]
    controls = [(None, base)] + [
        (None, f) for t, f in options if t["index"] is None and not flags(f, base)
    ]
    best = max(controls, key=lambda x: score(x[1]))
    leaders = {}
    for t, f in options:
        i = t["index"]
        if i is None:
            continue
        slot = t["slot"]
        if flags(f, base, slot) or any(not improves(f, c) for _, c in controls):
            continue
        family = code(catalog[i])
        delta = f["counts"][slot - 1] - next(
            s["count"] for s in row["slots"] if s["slot"] == slot
        )
        if not agreement(
            {"slot": slot, "code": family, "delta": delta}, row["slots"], catalog
        ):
            continue
        key = (slot, family)
        if key not in leaders or score(f) > score(leaders[key][1]):
            leaders[key] = (i, f)
    ranked = sorted(leaders.values(), key=lambda x: -score(x[1]))
    if ranked and (
        len(ranked) < 2 or score(ranked[0][1]) - score(ranked[1][1]) >= 0.005
    ):
        return ranked[0]
    return best


def inspect(args, jobs):
    return draw(
        args,
        [{**p, "pair": {"slot": 1, "inspect_only": True}} for p in jobs],
        paired=True,
    )


def replay(args, group, pairs, rows, catalog):
    jobs = [j for j, _ in pairs]
    prior = previous(jobs, args.residual_results, group)
    checked = inspect(args, [p for j, p in zip(jobs, prior) if j["kage"] != p["kage"]])
    save(args.out / (group + "-prior.jsonl"), checked)
    old = {r["id"]: r["result"] for r in checked}
    active = {r["id"]: r for r in rows}
    if len(active) != len(rows):
        raise ValueError("duplicate search")
    replay_jobs = {}
    decisions = []
    for j, p in zip(jobs, prior):
        n = p["id"]
        record = active.pop(n, None)
        base = record["trials"][0]["base"] if record else old.get(n)
        if n in old and old[n] != base:
            raise ValueError("prior cannot be replayed")
        if base and base["kage"] != p["kage"]:
            raise ValueError("changed baseline")
        arms = {"prior": (p, base)}
        arms["overlap"] = (j, None) if n in old and duplicate(base) else arms["prior"]
        for arm in ["fixed", "joint"]:
            if record is None:
                arms[arm] = arms["overlap"]
                continue
            i, fit = decide(record, catalog, arm == "joint")
            if fit == base:
                arms[arm] = arms["overlap"]
                continue
            deps = p["deps"] if i is None else {**p["deps"], **catalog[i]["deps"]}
            cand = reachable({**p, "kage": fit["kage"], "deps": deps})
            if (
                len(changes(j["kage"], cand["kage"])) > 1
                or j["kage"].split("$")[0] != cand["kage"].split("$")[0]
            ):
                raise ValueError("more than one identity changed")
            replay_jobs[n, fit["kage"]] = (cand, fit, record["reference"])
            arms[arm] = cand, fit
        # An independent small-size veto after ranking, never fall through
        # to the next component when a 128 px winner loses at 24 px.
        arms["checked"] = arms["joint"]
        if (
            record
            and arms["joint"][1] is not None
            and arms["joint"][1]["small"] < base["small"]
        ):
            arms["checked"] = arms["overlap"]
        decisions.append(arms)
    if active:
        raise ValueError("unknown search inputs")
    seq = list(replay_jobs.values())
    for (_, expected, reference), r in zip(seq, inspect(args, [j for j, _, _ in seq])):
        if r["reference"] != reference or r["result"] != expected:
            raise ValueError("fit changed during replay")
    return decisions, len(seq)


def evaluate(args, group, pairs, rows, catalog):
    from crown_rank import result
    from crown_residual import table

    # No held-out labels are read by the chooser or replay.
    decisions, checked = replay(args, group, pairs, rows, catalog)
    cases, review, _ = labels(args) if group == "natural" else ({}, {}, [])
    old = table(args.residual_results / (group + "-audit.tsv"))
    if [x["id"] for x in old] != [j["id"] for j, _ in pairs]:
        raise ValueError("wrong audit")
    report = []
    selected = []
    for (job, key), arms, initial in zip(pairs, decisions, old):
        n = job["id"]
        entry = {"id": n}
        for arm, (proposal, fit) in arms.items():
            changed = changes(job["kage"], proposal["kage"])
            pick = None
            if changed:
                (slot,) = changed
                name = names(proposal["kage"])[slot]
                pick = {"slot": slot, "code": unicode_base(name)}
                entry[arm + "_name"] = name
            if key is None:
                item = {
                    "pick": pick,
                    "candidate": proposal,
                    "roles": " ".join((fit or {}).get("roles") or []),
                }
                status, both = natural_status(
                    cases.get(n), item, review.get(n, {"before": "excluded"})
                )
                entry[arm + "_pair"] = both
            else:
                status = result(pick, None, None, key)
            entry[arm] = status
            if arm == "prior" and (
                status != initial["guarded"]
                or (key is None and both != initial["guarded_pair"])
            ):
                raise ValueError("wrong previous decision " + n)
            entry[arm + "_layout"] = (
                proposal["kage"] != arms["prior"][0]["kage"] and fit is not None
            )
            entry[arm + "_replaced"] = entry[arm + "_layout"] and names(
                proposal["kage"]
            ) != names(arms["prior"][0]["kage"])
            if fit:
                for k in ("iou", "high", "small", "counter_error"):
                    entry[arm + "_" + k] = fit[k]
                entry[arm + "_shared"] = max(fit["shared"])
        if arms["checked"][0]["kage"] != job["kage"]:
            selected.append(arms["checked"][0])
        report.append(entry)
    save(args.out / (group + "-changes.jsonl"), selected)
    write(args.out / (group + "-audit.tsv"), report)
    summary = {
        "active": len(rows),
        "replayed": checked,
        "combinations": sum(t["combinations"] for r in rows for t in r["trials"]),
    }
    for arm in ("prior", "overlap", "fixed", "joint", "checked"):
        summary[arm] = {
            "outcome": dict(Counter(x[arm] for x in report)),
            "pair": dict(Counter(x[arm + "_pair"] for x in report))
            if group == "natural"
            else {},
            "layouts": sum(x[arm + "_layout"] for x in report),
            "replacements": sum(x[arm + "_replaced"] for x in report),
            "lost": sum(x["prior"] == "match" and x[arm] != "match" for x in report),
        }
    print(group, summary, flush=True)
    return summary


def boundary_probe(args, rows, catalog):
    """Post-selection diagnostic. Vary both facing edges of a vertical pair."""
    priors = {
        j["id"]: j for j in read_cases(args.residual_results / "natural-changes.jsonl")
    }
    audit = []
    for row in rows:
        n = row["id"]
        base = row["trials"][0]["base"]
        if (
            n not in priors
            or not duplicate(base)
            or base.get("roles") != ["top", "bottom"]
        ):
            continue
        alternatives = [
            (t["index"], f)
            for t in row["trials"]
            if t["index"] is not None
            and t["slot"] == 2
            and code(catalog[t["index"]]) != unicode_base(names(base["kage"])[2])
            for f in t["joint"]
        ]
        if not alternatives:
            continue
        i, seed = max(alternatives, key=lambda item: item[1]["iou"])
        prior = priors[n]
        shifts = [(x, y) for x in range(-5, 10) for y in range(-18, 5)]
        jobs = []
        for x, y in shifts:
            entries = seed["kage"].split("$")
            for slot, axis, step in ((1, 6, x), (2, 4, y)):
                fields = entries[slot].split(":")
                fields[axis] = str(round(float(fields[axis]) + step, 1))
                entries[slot] = ":".join(fields)
            jobs.append(
                reachable(
                    {
                        "id": n,
                        "src": prior["src"],
                        "gid": prior["gid"],
                        "kage": "$".join(entries),
                        "deps": {**prior["deps"], **catalog[i]["deps"]},
                    }
                )
            )
        for (x, y), item in zip(shifts, inspect(args, jobs)):
            f = item["result"]
            audit.append(
                {
                    "id": n,
                    "upper": x,
                    "lower": y,
                    "kage": f["kage"],
                    "iou": f["iou"],
                    "high": f["high"],
                    "small": f["small"],
                    "structure": " ".join(warnings(f, base)),
                    "flags": " ".join(flags(f, base, 2)),
                    "small_loss": f["small"] < base["small"],
                }
            )
    write(args.out / "boundary.tsv", audit)


def main():
    args = cli(ranking=True, retrieval=True, placement=True, residual=True, paired=True)
    catalog, groups, known = setup(args)
    summary = {}
    for group, pairs in groups.items():
        rows = search(args, group, pairs, catalog, known)
        summary[group] = evaluate(args, group, pairs, rows, catalog)
        if group == "natural":
            boundary_probe(args, rows, catalog)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
