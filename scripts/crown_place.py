"""Search competing single-slot placements without changing the donor list."""

import csv
import json
from collections import Counter
from pathlib import Path

from crown_missing import cli, code, read_cases, run, save
from crown_rank import choose, correspondences, evaluate, intact, measure
from crown_retrieve import PATHS, combine, han, prepare, restrict, rules, screened
from crown_search import part
from crown_usage import unicode_base


def setup(args):
    if args.retrieved.resolve() == args.out.resolve():
        raise ValueError("use a separate output")
    db, rows, catalog, groups = prepare(args)
    if json.loads((args.retrieved / "catalog.json").read_text()) != catalog:
        raise ValueError("retrieval dictionary changed")
    return db, rows, catalog, groups


def original(args, group, known):
    base = read_cases(args.joint / (group + ".jsonl"))
    extra = read_cases(args.retrieved / (group + "-extra.jsonl"))
    if len(base) != len(extra):
        raise ValueError("incomplete baseline")
    for a, b in zip(base, extra):
        r = combine(a, b)
        r["search"] = screened(restrict(r["search"], PATHS["expanded"]), known)
        yield r


def layouts(search, catalog):
    """Only observed placements, overlap and retrieval paths enter this shortlist."""
    jobs = []
    for s in search["slots"]:
        idx = s["slot"]
        current = s["control"]
        entry = current["kage"].split("$")[idx]
        src = unicode_base(part(entry))
        ranked = []
        skipped = []
        for t in s["trials"]:
            if code(catalog[t["index"]]) == src:
                continue
            if "fit" in t:
                f = t["fit"]
                ranked.append((f["iou"] + f["high"], t))
            elif (
                0.055 < current["iou"] - t["seed"] <= 0.095
                and len(t.get("paths", [])) >= 2
            ):
                skipped.append((t["seed"], t))
        if not (ranked or skipped):
            continue
        jobs.append({"slot": idx, "entry": entry})
        for pool, limit in ((ranked, 4), (skipped, 2)):
            seen = set()
            for _, t in sorted(pool, key=lambda item: -item[0]):
                if t["index"] in seen:
                    continue
                seen.add(t["index"])
                job = {"slot": idx, "index": t["index"], "count": t["count"]}
                if "fit" in t:
                    job["entry"] = t["fit"]["kage"].split("$")[idx]
                jobs.append(job)
                if len(seen) >= limit:
                    break
    return jobs


def search(args, group, pairs, baseline, catalog):
    if [j["id"] for j, _ in pairs] != [t["id"] for t in baseline]:
        raise ValueError("case order changed")
    jobs = [
        {**j, "layouts": layouts(t["search"], catalog)}
        for (j, k), t in zip(pairs, baseline)
    ]
    requests = [j for j in jobs if j["layouts"]]
    print(group, len(requests), sum(len(j["layouts"]) for j in requests), flush=True)
    results = iter(run(args, requests, rank=True))
    records = []
    for j, prior in zip(jobs, baseline):
        record = {"id": j["id"], "placements": []}
        if j["layouts"]:
            r = next(results)
            if (
                any(r[k] != prior[k] for k in ("id", "reference", "original", "before"))
                or r["search"]["original"] != prior["search"]["original"]
            ):
                raise ValueError("baseline changed " + r["id"])
            found = {t["id"]: t for s in r["search"]["slots"] for t in s["trials"]}
            if sorted(found) != list(range(len(j["layouts"]))):
                raise ValueError("incomplete placement trial " + j["id"])
            record["placements"] = [
                {**layout, **found[i]} for i, layout in enumerate(j["layouts"])
            ]
        records.append(record)
    save(args.out / (group + "-layouts.jsonl"), records)
    return records


# All arms retain the original candidates. The position-only comparator gets
# the same search, and cannot lower either of the previous IoU requirements.
METHODS = ("base", "adjusted_only", "best", "multiple", "restart", "broad", "joint")


def eligible(slot, req, catalog, prior):
    # Only new placements use this gate; keep the previous candidate list intact.
    family = code(catalog[req["index"]])
    name = part(slot["control"]["kage"].split("$")[slot["slot"]])
    if name.startswith("local-stroke-"):
        # An earlier geometric edit renamed this reference. Do not consult
        # the hidden original for synthetic additions, omissions or swaps.
        name = prior[slot["slot"]]
    return han(family) and unicode_base(name) != family


def extend(search, record, method, catalog, prior):
    if method == "base":
        return search
    if method not in METHODS:
        raise ValueError("unknown method")
    slots = {
        s["slot"]: {**s, "trials": list(s["trials"]), "extra_controls": []}
        for s in search["slots"]
    }
    for req in record["placements"]:
        slot = slots[req["slot"]]
        if "index" not in req:
            slot["extra_controls"].append(req["fits"][0])
            continue
        if method == "adjusted_only" or not eligible(slot, req, catalog, prior):
            continue
        restarted = "entry" not in req
        if restarted and method not in ("restart", "broad", "joint"):
            continue
        for fit in req["fits"]:
            if fit["rank"] != 1:
                if method in ("best", "restart"):
                    continue
                if method != "broad" and intact(search["original"], req["fits"][0]):
                    continue
            slot["trials"].append(
                {
                    "index": req["index"],
                    "count": req["count"],
                    "fit": fit,
                    "restart": restarted,
                    "layout": req["id"],
                }
            )
    return {**search, "slots": list(slots.values())}


def decide(search, record, catalog, old, prior):
    views = {m: extend(search, record, m, catalog, prior) for m in METHODS}
    evidence = correspondences(old)
    choices = {
        m: choose(view, catalog, True, corresponding=evidence)
        for m, view in views.items()
    }
    return views, {m: p for m, (p, _) in choices.items()}, choices["joint"][1]


def assess(db, row, group, key, trial, old, catalog, families):
    views, picks, reason = decide(trial["search"], trial, catalog, old, row["parts"])
    fields, p = evaluate(
        db,
        row,
        group,
        key,
        {**trial, "search": views["joint"]},
        catalog,
        families,
        picks,
        reason,
    )
    fields["adjusted"] = bool(trial["placements"])
    fields["tested"] = sum(t["searched"] for t in trial["placements"])
    fields["donors"] = sum("index" in t for t in trial["placements"])
    fields["restarted"] = sum("entry" not in t for t in trial["placements"])
    if p:
        slot = next(s for s in views["joint"]["slots"] if s["slot"] == p["slot"])
        controls = [slot["control"], *slot["extra_controls"]]
        fields.update(
            control=max(c["iou"] for c in controls),
            control256=max(c["high"] for c in controls),
            donor_rank=p["fit"].get("rank"),
            from_restart=p.get("restart", False),
        )
        if "layout" in p:
            first = trial["placements"][p["layout"]]["fits"][0]
            fields.update(
                layout_id=p["layout"],
                top_safe=intact(views["joint"]["original"], first),
                top_iou=first["iou"],
                top_joins=first["links"]["joins"],
                chosen_joins=p["fit"]["links"]["joins"],
            )
        base = picks["base"]
        if base:
            fields["prior_part"] = catalog[base["index"]]["name"]
    return fields, p


def validate(args, group, stats):
    def table(directory):
        with (directory / (group + "-audit.tsv")).open() as f:
            return list(csv.DictReader(f, delimiter="\t"))

    rows = table(args.out)
    before = table(args.retrieved)
    if len(rows) != len(before):
        raise ValueError("incomplete prior assessment")
    for r, b in zip(rows, before):
        if any(
            (r.get(k) or "") != (b.get(was) or "")
            for k, was in (
                ("id", "id"),
                ("base", "joint"),
                ("base_choice", "joint_choice"),
                ("base_pair", "joint_pair"),
                ("slot", "slot"),
                ("code", "code"),
                ("removed", "removed"),
                ("copied", "copied"),
                ("substitute", "substitute"),
            )
        ):
            raise ValueError(
                "baseline selection or perturbation changed for " + r["id"]
            )
    stats["transitions"] = dict(
        Counter(a["base"] + "-" + a["joint"] for a in rows if a["base"] != a["joint"])
    )
    stats["adjusted"] = sum(r["adjusted"] == "True" for r in rows)
    for key in ("tested", "restarted", "donors"):
        stats[key] = sum(int(r[key]) for r in rows)
    stats["rescued"] = sum(r.get("top_safe") == "False" for r in rows)
    stats["rescued_match"] = sum(
        r.get("top_safe") == "False" and r["joint"] == "match" for r in rows
    )


def measure_group(args, db, rows, catalog, group, pairs, baseline, records, common):
    if len(records) != len(baseline):
        raise ValueError("missing placements")
    raw = []
    for prior, record in zip(baseline, records):
        if prior["id"] != record["id"]:
            raise ValueError("mismatched layouts")
        raw.append({**prior, **record})
    stats, cards = measure(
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
        families=common,
    )
    validate(args, group, stats)
    lookup = {r["id"]: r for r in raw}
    originals = {
        r["id"]: r for r in read_cases(args.retrieved / (group + "-changes.jsonl"))
    }
    for card in cards:
        trial = lookup[card["id"]]
        if card.get("top_safe") is False:
            top = trial["placements"][card["layout_id"]]["fits"][0]
            card["rejected"] = top["image"]
            card["rejected_entry"] = top["kage"].split("$")[card["changed_slot"]]
        if card["id"] in originals:
            old = originals[card["id"]]
            card["previous_image"] = next(
                t["fit"]["image"]
                for s in trial["search"]["slots"]
                for t in s["trials"]
                if t.get("fit", {}).get("kage") == old["kage"]
            )
    print(group, stats["joint"], flush=True)
    return stats, cards


def write_report(args, summary, cards):
    (args.out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    template = Path(__file__).with_name("crown_rank.html").read_text()
    data = json.dumps(
        {"stats": summary, "cards": cards, "placement": True}, ensure_ascii=False
    ).replace("<", "\\u003c")
    (args.out / "index.html").write_text(template.replace("__REPORT__", data))


def main():
    args = cli(ranking=True, retrieval=True, placement=True)
    db, rows, catalog, groups = setup(args)
    common, _, known = rules(catalog)
    summary = {}
    cards = []
    for group, pairs in groups.items():
        base = list(original(args, group, known))
        records = search(args, group, pairs, base, catalog)
        summary[group], examples = measure_group(
            args, db, rows, catalog, group, pairs, base, records, common
        )
        cards.extend(examples)
    write_report(args, summary, cards)


if __name__ == "__main__":
    main()
