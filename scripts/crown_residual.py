"""Fixed-budget component retrieval. Freeze the search before running evaluation."""

import csv
import json
from collections import Counter
from pathlib import Path

from crown_missing import cli, code, read_cases, run, save
from crown_place import extend, layouts, original, setup
from crown_rank import choose, correspondences
from crown_retrieve import rules
from crown_search import part
from crown_usage import unicode_base

METHODS = ("pooled", "wide", "owned", "blend", "limited")
ALL = (
    "base",
    "pooled",
    "wide",
    "owned",
    "blend",
    "reset",
    "plain",
    "limited",
    "weak",
    "guarded",
)


def preserve(previous, orders, catalog):
    # Allow at most a quarter of the supplementary budget to change.
    # Favor a second spelling of a leading family over unrelated additions.
    budget = len(previous)
    owned = orders["owned"][: min(2, budget // 4)]
    bases = {code(catalog[i]) for i in owned}
    ranked = sorted(
        previous,
        key=lambda t: (
            code(catalog[t["index"]]) not in bases,
            -len(t["paths"]),
            t["index"] not in orders["wide"],
            t["index"] not in orders["owned"],
            t["index"],
        ),
    )
    return list(dict.fromkeys([*owned, *(t["index"] for t in ranked)]))[:budget]


def agreement(pick, slots, catalog):
    if not pick or abs(pick["delta"]) <= 1:
        return True
    s = next(s for s in slots if s["slot"] == pick["slot"])
    return all(
        order and code(catalog[order[0]]) == pick["code"]
        for order in (s["leaders"], s["wide"])
    )


def blend(previous, orders):
    # Keep the two leading residual matches. Protect the existing paths
    # that independently agreed on a placement, then alternate the views.
    votes = [t["index"] for t in previous if len(t["paths"]) >= 2]
    rest = [i for pair in zip(orders["owned"], orders["wide"]) for i in pair]
    return list(dict.fromkeys(orders["owned"][:2] + votes + rest))[: len(previous)]


def plan(search):
    plans = [{"retained": [], "previous": []} for _ in (1, 2)]
    for s in search["slots"]:
        req = plans[s["slot"] - 1]
        for t in s["trials"]:
            if not t.get("previous"):
                req["previous" if "paths" in t else "retained"].append(t["index"])
        if len(set(req["previous"] + req["retained"])) != len(
            req["previous"] + req["retained"]
        ):
            raise ValueError("duplicate prior candidates")
    return plans


def probe(args, pairs, base, group):
    if [j["id"] for j, _ in pairs] != [r["id"] for r in base]:
        raise ValueError("different order")
    jobs = [
        {**job, "residual": plan(old["search"])} for (job, _), old in zip(pairs, base)
    ]
    print("probe", group, len(jobs), flush=True)
    data = run(args, jobs, rank=True)
    for old, new in zip(base, data):
        if any(
            old[k] != new[k] for k in ("id", "before", "reference", "original")
        ) or old["search"].get("original") != new["search"].get("original"):
            raise ValueError("input changed " + old["id"])

        def controls(r):
            return [
                {k: s[k] for k in ("slot", "role", "count", "control")}
                for s in r["search"]["slots"]
            ]

        if controls(old) != controls(new):
            raise ValueError("control changed " + old["id"])
    save(args.out / (group + "-probe.jsonl"), data)
    return data


def init(args):
    if args.placed.resolve() == args.out.resolve():
        raise ValueError("need a new directory")
    db, rows, catalog, groups = setup(args)
    if json.loads((args.placed / "catalog.json").read_text()) != catalog:
        raise ValueError("placements use another dictionary")
    _, _, known = rules(catalog)
    (args.out / "catalog.json").write_text(
        json.dumps(
            [{**d, "eligible": i in known} for i, d in enumerate(catalog)],
            ensure_ascii=False,
        )
    )
    return db, rows, catalog, groups, known


def variants(old, new, known, catalog):
    if old["id"] != new["id"]:
        raise ValueError("residual case order changed")
    search = old["search"]
    versions = {k: {**search, "slots": []} for k in METHODS}
    extra = new["search"]["slots"]
    if len(search["slots"]) != len(extra):
        raise ValueError("changed slot count")
    for s, q in zip(search["slots"], extra):
        if s["slot"] != q["slot"] or s["control"] != q["control"]:
            raise ValueError("changed position")
        retained = [t for t in s["trials"] if "paths" not in t]
        cache = {t["index"]: t for t in s["trials"] if "paths" in t}
        n = len(cache)
        cache.update({t["index"]: t for t in q["trials"]})
        for name, v in versions.items():
            prior = [t for t in s["trials"] if "paths" in t]
            if name == "blend":
                order = blend(prior, q["orders"])
            elif name == "limited":
                order = preserve(prior, q["orders"], catalog)
            else:
                order = q["orders"][name]
            if len(order) != n or len(set(order)) != n or not set(order) <= known:
                raise ValueError("changed budget or dictionary")
            # Retain catalog order as the tie-breaker and give each new
            # retrieval only one vote for the old two-path restart rule.
            trials = retained + [cache[i] for i in sorted(order)]
            if len(s["trials"]) != len(trials):
                raise ValueError("budget mismatch")
            v["slots"].append(
                {
                    **s,
                    "trials": trials,
                    "leaders": q["orders"]["owned"][:2],
                    "wide": q["orders"]["wide"][:1],
                }
            )
    return {"base": search, **versions}


def layout_key(t):
    return (
        t["slot"],
        t.get("index"),
        t.get("count"),
        t.get("entry"),
        t.get("reset", False),
    )


def retry(search, catalog, regular, *, weak_only=False):
    extra = list(regular)
    for s in search["slots"]:
        k = s["slot"]
        if weak_only and s["control"]["support"] >= 0.75:
            continue
        entry = s["control"]["kage"].split("$")[k]
        for t in s["trials"]:
            if (
                t.get("paths") != ["probe"]
                or t["index"] not in s["leaders"]
                or "fit" in t
            ):
                continue
            if code(catalog[t["index"]]) == unicode_base(part(entry)):
                continue
            if not any(j["slot"] == k and "index" not in j for j in extra):
                extra.append({"slot": k, "entry": entry})
            extra.append(
                {"slot": k, "index": t["index"], "count": t["count"], "reset": True}
            )
    return extra


def place(args, group, pairs, base, alternatives, catalog):
    prior = read_cases(args.placed / (group + "-layouts.jsonl"))
    if [r["id"] for r in prior] != [r["id"] for r in base]:
        raise ValueError("missing cached layouts")
    jobs = []
    work = []
    for (job, _), old, arms in zip(pairs, prior, alternatives):
        cache = {layout_key(t): t for t in old["placements"]}
        order = {name: layouts(s, catalog) for name, s in arms.items()}
        order["reset"] = retry(arms["blend"], catalog, order["blend"])
        order["plain"] = order["limited"]
        order["weak"] = retry(arms["limited"], catalog, order["plain"], weak_only=True)
        order["limited"] = retry(arms["limited"], catalog, order["limited"])
        if [layout_key(t) for t in order["base"]] != list(cache):
            raise ValueError("old shortlist changed " + old["id"])
        extra = {
            layout_key(t): t
            for name, entries in order.items()
            for t in entries
            if layout_key(t) not in cache
        }
        if extra:
            jobs.append({**job, "layouts": list(extra.values())})
        work.append((order, cache, list(extra)))
    print("layouts", group, len(jobs), sum(len(j["layouts"]) for j in jobs), flush=True)
    path = args.out / (group + "-extra-layouts.jsonl")
    out = run(args, jobs, rank=True) if jobs else []
    save(path, out)
    results(base, work, out)
    return work


def results(base, work, out):
    records = iter(out)
    for old, (_, cache, keys) in zip(base, work):
        if not keys:
            continue
        r = next(records)
        if (
            any(old[k] != r[k] for k in ("id", "original", "reference", "before"))
            or r["search"]["original"] != old["search"]["original"]
        ):
            raise ValueError("placement input changed")
        found = {t["id"]: t for s in r["search"]["slots"] for t in s["trials"]}
        if sorted(found) != list(range(len(keys))):
            raise ValueError("missing layout")
        for j, key in enumerate(keys):
            cache[key] = found[j]
    if next(records, None) is not None:
        raise ValueError("excess records")


def pool_name(method):
    return {"reset": "blend", "plain": "limited", "weak": "limited"}.get(method, method)


def placed(arms, work, catalog, names):
    order, cache, _ = work
    views = {}
    for method in order:
        search = arms[pool_name(method)]
        placements = [
            {**t, **cache[layout_key(t)], "id": j} for j, t in enumerate(order[method])
        ]
        views[method] = extend(
            search, {"placements": placements}, "joint", catalog, names
        )
    return views


def table(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write(path, items):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=list(dict.fromkeys(k for item in items for k in item)),
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerows(items)


def select_all(args, group, pairs, rows, catalog, base, arms, work):
    from crown_rank import previous, proposal

    earlier = previous(args, group, directory=args.joint)
    if [r["id"] for r in earlier] != [r["id"] for r in base]:
        raise ValueError("prior differs")
    decisions = []
    for (job, _), old, a, w in zip(pairs, earlier, arms, work):
        evidence = correspondences(old)
        views = placed(a, w, catalog, rows[job["id"]]["parts"])
        variants = {}
        for method, view in views.items():
            p, reason = choose(view, catalog, True, corresponding=evidence)
            picked = proposal(job, p, catalog) if p else None
            indices = w[0][method]
            variants[method] = {
                "candidate": picked,
                "reason": reason,
                "pick": p,
                "reset": bool(
                    p and "layout" in p and indices[p["layout"]].get("reset")
                ),
                "n": sum(len(s["trials"]) for s in a[pool_name(method)]["slots"]),
                "placements": len(indices),
                "tested": sum(w[1][layout_key(t)]["searched"] for t in indices),
                "pool": {
                    s["slot"]: [(x["index"], "fit" in x) for x in s["trials"]]
                    for s in view["slots"]
                },
            }
        best = variants["weak"]
        variants["guarded"] = (
            best
            if agreement(best["pick"], a["limited"]["slots"], catalog)
            else {
                **best,
                "candidate": None,
                "pick": None,
                "reason": "disagree",
                "reset": False,
            }
        )
        decisions.append(variants)
    return decisions


def replay(args, group, base, decisions):
    from crown_strokes import draw

    trials = {}
    for r, arms in zip(base, decisions):
        for item in arms.values():
            if job := item["candidate"]:
                key = (job["id"], job["kage"])
                if key not in trials:
                    trials[key] = (
                        {**job, "id": str(len(trials)), "oracle": {}},
                        r["reference"],
                    )
                elif trials[key][0]["deps"] != job["deps"]:
                    raise ValueError("dependency conflict")
    images = draw(args, [j for j, _ in trials.values()], oracle=True) if trials else []
    checked = {}
    for (key, (_, reference)), result in zip(trials.items(), images):
        if result["reference"] != reference:
            raise ValueError("reference changed in replay")
        checked[key] = result["result"]
    for arms in decisions:
        for item in arms.values():
            if job := item["candidate"]:
                v = checked[job["id"], job["kage"]]
                fit = item["pick"]["fit"]
                if any(
                    v[k] != fit[k]
                    for k in (
                        "iou",
                        "high",
                        "links",
                        "topology",
                        "image",
                        "image256",
                        "kage",
                    )
                ):
                    raise ValueError("replay differs " + job["id"])
                item["roles"] = " ".join(v.get("roles") or [])
    print(group, len(checked), "distinct proposals replayed", flush=True)
    return len(checked)


def verify_previous(args, group, base, decisions):
    old = {r["id"]: r for r in read_cases(args.placed / (group + "-changes.jsonl"))}
    for r, arms in zip(base, decisions):
        job = arms["base"]["candidate"]
        prior = old.pop(r["id"], None)
        if bool(job) != bool(prior) or (
            job and any(job[k] != prior[k] for k in ("gid", "src", "kage", "deps"))
        ):
            raise ValueError("previous decision differs " + r["id"])
    if old:
        raise ValueError("prior decisions missing")


def stage(item, catalog, slot, wanted):
    candidates = [
        fit for idx, fit in item["pool"].get(slot, []) if code(catalog[idx]) == wanted
    ]
    p = item["pick"]
    if p and (p["slot"], p["code"]) == (slot, wanted):
        return "match"
    if not candidates:
        return "miss"
    return "unselected" if any(candidates) else "no_fit"


def natural_status(case, item, old):
    """Use the spatial audit after ranking. Match aliases on the same role."""
    from crown_oracle import classify, verdict

    p = item["pick"]
    if not p:
        return "hold", old["before"]
    if not old.get("aligned") or item["roles"] != old["roles"]:
        return "unverified", "excluded"
    slots = classify(
        {**case, "after": item["candidate"]}, "after", old["aligned"].split()
    )
    side = p["slot"] - 1
    status = (
        "match"
        if slots[side]["matched"]
        else "unverified"
        if slots[side]["tag"] == "unknown"
        else "wrong"
    )
    if status == "wrong" and old["before_tags"].split()[side] not in (
        "different",
        "unknown",
    ):
        status = "damage"
    return status, verdict(slots)


def labels(args):
    # Imported only after retrieval, placement, selection and replay.
    from crown_oracle import load

    cases, _ = load(args)
    audit = table(args.diagnosis / "audit.tsv")
    if [r["id"] for r in audit] != [r["id"] for r in cases]:
        raise ValueError("wrong spatial benchmark")
    wanted = table(args.diagnosis / "single.tsv")
    review = {r["id"]: r for r in audit}
    for c in cases:
        r = review[c["id"]]
        if (
            r["cp"] != c["cp"]
            or r["defined"].split() != c["truth_names"]
            or float(r["before_128"]) != c["expected"]
        ):
            raise ValueError("changed spatial input")
    return {c["id"]: c for c in cases}, review, wanted


def slot_metrics(items, method):
    return dict(Counter(t[method] for t in items))


def failed_fit(view, slot, target, catalog):
    """Illustrate why the best target-family placement missed the final gate."""
    s = next(t for t in view["slots"] if t["slot"] == slot)
    pool = [
        t for t in s["trials"] if "fit" in t and code(catalog[t["index"]]) == target
    ]
    if not pool:
        return None
    t = max(pool, key=lambda x: x["fit"]["iou"])
    f = t["fit"]
    pick, reason = choose({**view, "slots": [{**s, "trials": [t]}]}, catalog, True)
    return {
        "name": catalog[t["index"]]["name"],
        "reason": "competition" if pick else reason,
        "support": f["support"],
        "image": f["image"],
        "iou": f["iou"],
        "high": f["high"],
        "links": f["links"],
        "topology": f["topology"],
    }


def summarize(args, group, pairs, base, catalog, decisions, rows, alternatives, work):
    from crown_rank import result

    natural = group == "natural"
    prior = table(args.placed / (group + "-audit.tsv"))
    if [t["id"] for t in prior] != [t["id"] for t in base]:
        raise ValueError("audit population differs")
    audit = []
    cards = []
    slots = []
    cases, review, targets = labels(args) if natural else ({}, {}, [])
    for (job, key), t, old, arms, shortlists, layout in zip(
        pairs, base, prior, decisions, alternatives, work
    ):
        i = job["id"]
        meta = review.get(i, {"before": "excluded"})
        if key and (key["code"] != old["code"] or key["slot"] != int(old["slot"])):
            raise ValueError("altered example changed")
        entry = {
            "id": i,
            "group": group,
            "cp": rows[i]["cp"],
            "initial": meta["before"],
            "input_iou": t["before"]["iou"],
            "budget": arms["base"]["n"],
        }
        if key:
            entry.update(key)
        for name in ALL:
            item = arms[name]
            pick = item["pick"]
            if item["n"] != entry["budget"]:
                raise ValueError("changed trial budget " + i)
            if natural:
                status, pair = natural_status(cases.get(i), item, meta)
                entry[name + "_pair"] = pair
            else:
                status = result(pick, None, None, key)
                entry[name + "_stage"] = stage(item, catalog, key["slot"], key["code"])
            entry[name] = status
            entry[name + "_layouts"] = item["placements"]
            entry[name + "_tested"] = item["tested"]
            entry[name + "_reason"] = item["reason"]
            if pick:
                f = pick["fit"]
                entry.update(
                    {
                        name + "_choice": str(pick["slot"])
                        + "/"
                        + catalog[pick["index"]]["name"],
                        name + "_iou": f["iou"],
                        name + "_high": f["high"],
                        name + "_support": f["support"],
                        name + "_delta": pick["delta"],
                        name + "_reset": item["reset"],
                    }
                )
        if not natural and entry["base"] != old["joint"]:
            raise ValueError("prior trial differs " + i)
        if natural and meta.get("aligned") and entry["base_pair"] != meta["after"]:
            raise ValueError("wrong baseline classification " + i)
        highlight = False
        failed = None
        for tr in targets:
            if tr["id"] != i:
                continue
            k = int(tr["slot"])
            expected = unicode_base(tr["target"])
            focus = (
                tr["stage"] == "no_retrieval"
                and tr["pool"] == "active"
                and tr["catalog_clear"] == "True"
            )
            record = {
                "id": i,
                "slot": k,
                "wanted": expected,
                "original_stage": tr["stage"],
                "focus": focus,
            }
            for name in ALL:
                record[name] = stage(arms[name], catalog, k, expected)
            if focus:
                highlight = True
                entry["focus"] = True
                entry["wanted"] = expected
                if record["guarded"] != "match":
                    view = placed(shortlists, layout, catalog, rows[i]["parts"])["weak"]
                    failed = failed_fit(view, k, expected, catalog)
                    if failed:
                        record["best_rejection"] = failed["reason"]
            slots.append(record)
        audit.append(entry)
        changed = entry.get("base_choice") != entry.get("guarded_choice")
        if (
            highlight
            or changed
            or entry["guarded"] in ("wrong", "damage")
            or natural
            and entry["guarded"] == "match"
        ):

            def picture(name, arms=arms, t=t):
                p = arms[name]["pick"]
                return p["fit"]["image"] if p else t["original"]

            cards.append(
                {
                    **entry,
                    "reference": t["reference"],
                    "input": t["original"],
                    "previous": picture("base"),
                    "image": picture("guarded"),
                    "failed": failed,
                    "changed": changed,
                }
            )
    write(args.out / (group + "-audit.tsv"), audit)
    save(
        args.out / (group + "-changes.jsonl"),
        (
            {**a["guarded"]["candidate"], "audit": e}
            for a, e in zip(decisions, audit)
            if a["guarded"]["candidate"]
        ),
    )
    stats = {"total": len(audit), "trials": sum(t["budget"] for t in audit)}
    if natural:
        write(args.out / "positions.tsv", slots)
        stats["aligned"] = sum(bool(r["aligned"]) for r in review.values())
        stats["initial_matches"] = sum(r["before"] == "match" for r in review.values())
    for name in ALL:
        scores = slot_metrics(audit, name)
        scores["layouts"] = sum(t[name + "_layouts"] for t in audit)
        scores["tested"] = sum(t[name + "_tested"] for t in audit)
        scores["selected_resets"] = sum(t.get(name + "_reset", False) for t in audit)
        scores["gained"] = sum(
            t[name] == "match" and t["base"] != "match" for t in audit
        )
        scores["lost"] = sum(t[name] != "match" and t["base"] == "match" for t in audit)
        scores["new_wrong"] = sum(
            t[name] in ("wrong", "damage") and t["base"] not in ("wrong", "damage")
            for t in audit
        )
        if natural:
            scores["pair"] = slot_metrics(audit, name + "_pair")
            scores["broken"] = sum(
                t["initial"] == "match" and t[name + "_pair"] != "match" for t in audit
            )
            scores["focus"] = slot_metrics([r for r in slots if r["focus"]], name)
            scores["positions"] = slot_metrics(slots, name)
        else:
            scores["positions"] = slot_metrics(audit, name + "_stage")
        stats[name] = scores
    print(group, stats["guarded"], flush=True)
    return stats, cards


def report(args, summary, cards):
    (args.out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    template = Path(__file__).with_suffix(".html").read_text()
    data = json.dumps(
        {"summary": summary, "cards": cards, "methods": ALL},
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    (args.out / "index.html").write_text(template.replace("{{results}}", data))


def main():
    args = cli(ranking=True, retrieval=True, placement=True, residual=True)
    if args.diagnosis.resolve() == args.out.resolve():
        raise ValueError("use a new report directory")
    db, rows, catalog, groups, known = init(args)
    summary = {}
    cards = []
    try:
        for group, pairs in groups.items():
            stats, examples = benchmark(args, group, pairs, rows, catalog, known)
            summary[group] = stats
            cards.extend(examples)
    finally:
        db.close()
    report(args, summary, cards)


def benchmark(args, group, pairs, rows, catalog, known):
    base = list(original(args, group, known))
    data = probe(args, pairs, base, group)
    if len(data) != len(base):
        raise ValueError("missing proposals")
    arms = [variants(a, n, known, catalog) for a, n in zip(base, data)]
    work = place(args, group, pairs, base, arms, catalog)
    decisions = select_all(args, group, pairs, rows, catalog, base, arms, work)
    verify_previous(args, group, base, decisions)
    checked = replay(args, group, base, decisions)
    stats, cards = summarize(
        args, group, pairs, base, catalog, decisions, rows, arms, work
    )
    stats["replayed"] = checked
    return stats, cards


if __name__ == "__main__":
    main()
