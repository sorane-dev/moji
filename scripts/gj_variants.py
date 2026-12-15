"""Render a selected family in stages, keeping disjoint patches independent."""

import argparse
import json
from collections import defaultdict
from types import SimpleNamespace

import gj_reuse as reuse
from build_part_usage import digest
from crown_missing import save
from crown_residual import write
from gj_boundary import resolve
from gj_contacts import Boundary, resolve_boxes, staged
from gj_open import inspect_choices
from gj_reuse import family
from gj_scattered import gaps


def regions(hits):
    """Transitive overlap in actual source positions, not bounding rectangles."""
    pending = list(hits)
    while pending:
        occupied = set(pending[0]["indices"])
        while True:
            before = len(occupied)
            for h in pending:
                if occupied.intersection(h["indices"]):
                    occupied.update(h["indices"])
            if len(occupied) == before:
                break
        yield [h for h in pending if occupied.intersection(h["indices"])]
        pending = [h for h in pending if not occupied.intersection(h["indices"])]


def key(h):
    return h["indices"][0], h["name"]


def trial_key(c):
    return c["trial"]["first"], c["trial"]["name"]


def plans(args, data, jobs):
    graphs = reuse.run(args, "contacts", jobs)
    matches = reuse.run(args, "locate", jobs)
    if args.noisy_stretch:
        for m in matches:
            m["geometry"] = reuse.prefer_replayed(m["geometry"])
    save(args.out / "locations.jsonl", matches)
    decisions = []
    groups = []
    for job, g, m in zip(jobs, graphs, matches):
        graph = Boundary(g)
        for hits in regions(m["geometry"]):
            primary = [h for h in hits if h["name"] in data["original"]]
            chosen, route = staged(graph, primary, hits)
            groups.append((job, primary or hits))
            decisions.append(
                {
                    "id": job["id"],
                    "choices": {"graph": chosen},
                    "route": route,
                    "hits": hits,
                }
            )
    resolve_boxes(args, groups, decisions)
    save(args.out / "regions.jsonl", decisions)
    return decisions, matches


def names(plan):
    choice = plan["choices"]["box"]
    if not choice or gaps(choice):
        return []
    return [
        h
        for h in plan["hits"]
        if h["indices"] == choice["indices"]
        and family(h["name"]) == family(choice["name"])
    ]


def stages(plans, original, passed):
    for plan in plans:
        group = names(plan)
        if not group:
            continue
        existing = [h for h in group if h["name"] in original]
        first = existing or group[:1]
        n = plan["id"]
        if passed is None:
            yield n, first
        elif not any(key(h) in passed[n] for h in first):
            yield n, [h for h in group if h not in first]


def targets(pairs):
    result = defaultdict(set)
    for n, group in pairs:
        result[n].update(map(key, group))
    return result


def run_stage(args, label, data, jobs, requested, all_cards):
    stage = SimpleNamespace(**vars(args))
    stage.out = args.out / label
    stage.out.mkdir()
    (stage.out / "library.json").write_text(json.dumps(data["lib"]))
    inputs = [{**j, "targets": sorted(requested[j["id"]])} for j in jobs]
    if not any(j["targets"] for j in inputs):
        return {"names": 0, "placements": 0, "glyphs": 0, "passing": 0}
    matches = reuse.run(stage, "scan", inputs)
    save(stage.out / "search.jsonl", matches)
    rows = reuse.measure(stage, data, matches)
    cards = reuse.classify(data, matches, rows)
    for n, c in cards.items():
        if n in all_cards:
            old = all_cards[n]
            if old["base"] != c["base"] or old["reference"] != c["reference"]:
                raise ValueError("reference or baseline changed between stages")
            old["trials"].extend(c["trials"])
        else:
            all_cards[n] = c
    return {
        "names": sum(len(m["trials"]) for m in matches),
        "placements": len(rows) - len(cards),
        "glyphs": len(cards),
        "passing": sum(
            any(not c["issues"] for c in card["trials"]) for card in cards.values()
        ),
    }


def passing(cards):
    result = defaultdict(set)
    for n, card in cards.items():
        result[n].update(trial_key(c) for c in card["trials"] if not c["issues"])
    return result


def improvements(plans, initial, extra, allowed):
    # Once a family is known to pass, compare any remaining forms in that
    # family only. A clearance check on the exact saved version runs later.
    for plan in plans:
        n = plan["id"]
        group = names(plan)
        if any(key(h) in allowed[n] for h in group):
            yield n, [h for h in group if key(h) not in (initial[n] | extra[n])]


def dominance(cards, challengers):
    """Keep the existing shape unless the challenger improves the minimum gain
    across 128 and 256 px and passes the same guards against its incumbent."""
    for n, keys in challengers.items():
        if not keys:
            continue
        options = cards[n]["trials"]
        for c in options:
            if c["issues"] or trial_key(c) not in keys:
                continue
            t = c["trial"]
            contenders = [
                r
                for r in options
                if not r["issues"]
                and trial_key(r) not in keys
                and r["trial"]["first"] == t["first"]
                and r["trial"]["count"] == t["count"]
                and family(r["trial"]["name"]) == family(t["name"])
            ]
            incumbent = max(contenders, key=lambda r: (r["score"], -r["trial"]["rms"]))
            if (
                reuse.regressions(c["fit"], incumbent["fit"])
                or c["score"] <= incumbent["score"]
            ):
                c["issues"].append("incumbent")


def competitors(plans, passed):
    for plan in plans:
        n = plan["id"]
        group = names(plan)
        if any(key(h) in passed[n] for h in group):
            selected = set(group[0]["indices"])
            yield (
                n,
                [
                    h
                    for h in plan["hits"]
                    if not gaps(h)
                    and h not in group
                    and selected.intersection(h["indices"])
                ],
            )


def finalize(args, data, cards, matches, allowed):
    # Quality-passing competitors can block a win, never become a new proposal.
    by_id = reuse.unique(matches)
    for n, card in cards.items():
        valid = [c for c in card["trials"] if not c["issues"]]
        valid.sort(key=lambda c: (-c["score"], -c["trial"]["count"], c["trial"]["rms"]))
        geometry = [
            {**h, "first": h["indices"][0], "count": len(h["indices"])}
            for h in by_id[n]["geometry"]
            if not gaps(h)
        ]
        card["balanced"], card["choices"] = reuse.choose(valid, geometry)
        by_id[n]["geometry"] = geometry
    # Retain the whole-graph and open-base guards, even for a lone winner.
    resolve(args, cards, list(by_id.values()))
    inspect_choices(args, cards, {})
    for n, card in cards.items():
        if (
            card["balanced"] == "candidate"
            and trial_key(card["choices"][0]) not in allowed[n]
        ):
            card["balanced"] = "boundary"
            card["reason"] = "competitor"


def check_parents(args, cards):
    """Inspect the original strokes before exporting any smaller replacement."""
    jobs = []
    for card in cards.values():
        if card["balanced"] == "candidate":
            t = card["choices"][0]["trial"]
            jobs.append({**card["job"], "region": [t["first"], t["count"]]})
    rows = reuse.run(args, "parents", jobs)
    save(args.out / "parents.jsonl", rows)
    for row in rows:
        if row["parents"]:
            card = cards[row["id"]]
            card["balanced"] = "boundary"
            card["reason"] = "partial_parent"
            card["parents"] = row["parents"]
    return {"checked": len(rows), "held": sum(bool(r["parents"]) for r in rows)}


def noisy_trials(decisions, cards):
    """Trace every noisy hit, including gaps and alternatives never rendered."""
    for plan in decisions:
        n = plan["id"]
        card = cards.get(n, {})
        for h in plan["hits"]:
            if not h.get("joint"):
                continue
            row = {
                "id": n,
                "indices": ",".join(map(str, h["indices"])),
                "name": h["name"],
                "seed": h["seed"],
                "chosen": plan["choices"]["box"] == h,
                "gapped": bool(gaps(h)),
            }
            trials = [
                c
                for c in card.get("trials", [])
                if c["trial"]["seed"] == h["seed"]
                and reuse.members(c["trial"]) == set(h["indices"])
            ]
            if not trials:
                yield {**row, "arm": "not_rendered"}
            for c in trials:
                t = c["trial"]
                yield {
                    **row,
                    "arm": t["arm"],
                    "entry": t[t["arm"]],
                    **{
                        f"probe_{k}": v
                        for k, v in t.get("probe", {}).items()
                        if t[t["arm"]] == t["balanced"]
                    },
                    **{
                        f"delta_{size}": c["fit"][size] - card["base"][size]
                        for size in reuse.SIZES
                    },
                    "issues": ",".join(c["issues"]),
                    "proposed": card["balanced"] == "candidate"
                    and c == card["choices"][0],
                }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--probe-stretch",
        action="store_true",
        help="run noisy stretch and measure neighboring placements without changing selection",
    )
    mode.add_argument(
        "--noisy-stretch",
        action="store_true",
        help="also recover KAGE pivots with bounded coordinate errors",
    )
    mode.add_argument(
        "--recover-stretch",
        action="store_true",
        help="try KAGE stretch pivots in both lookup and placement",
    )
    parser.add_argument(
        "--check-parents",
        action="store_true",
        help="hold a replacement nested inside a larger part matching all but one point",
    )
    args = reuse.cli(parser)
    if args.probe_stretch:
        args.noisy_stretch = True
    if any(args.out.iterdir()):
        raise ValueError("choose an empty output directory")
    data = reuse.prepare(args)
    jobs = [j for j in data["jobs"] if j["id"] not in data["protected"]]
    decisions, matches = plans(args, data, jobs)
    cards = {}
    initial = targets(stages(decisions, data["original"], None))
    stats = {
        "inputs": {
            k: digest(getattr(args, k))
            for k in ("catalog", "dictionary", "index", "subset")
        },
        "binaries": {k: digest(args.bin / k) for k in ("gj_reuse", "crown_fit")},
    }
    if args.noisy_stretch:
        stats["noisy_stretch"] = True
        stats["probe_stretch"] = args.probe_stretch
    elif args.recover_stretch:
        stats["recover_stretch"] = True
    stats["first"] = run_stage(args, "first", data, jobs, initial, cards)
    extra = targets(stages(decisions, data["original"], passing(cards)))
    stats["extra"] = run_stage(args, "extra", data, jobs, extra, cards)
    challengers = targets(improvements(decisions, initial, extra, passing(cards)))
    stats["challengers"] = run_stage(
        args, "challengers", data, jobs, challengers, cards
    )
    dominance(cards, challengers)
    allowed = passing(cards)
    check = targets(competitors(decisions, allowed))
    stats["competition"] = run_stage(args, "competition", data, jobs, check, cards)
    finalize(args, data, cards, matches, allowed)
    if args.check_parents:
        stats["parents"] = check_parents(args, cards)
    if args.noisy_stretch:
        write(args.out / "noisy.tsv", list(noisy_trials(decisions, cards)))
    stats["replayed"] = reuse.verify(args, data, cards)
    stats["direct_strokes"] = sum(c["trial"]["count"] for c in reuse.selected(cards))
    audit = []
    for j in jobs:
        n = j["id"]
        c = cards.get(n)
        audit.append(
            {
                "id": n,
                "first": len(initial[n]),
                "extra": len(extra[n]),
                "competition": len(check[n]),
                "challengers": len(challengers[n]),
                "status": c["balanced"] if c else "not_rendered",
                "reason": c.get("reason", "") if c else "",
                "chosen": c["choices"][0]["trial"]["name"]
                if c and c["balanced"] == "candidate"
                else "",
            }
        )
    write(args.out / "audit.tsv", audit)
    reuse.gallery(args, data, cards, stats)
    (args.out / "summary.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
