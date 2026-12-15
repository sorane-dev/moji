"""Isolated evaluation of painted slot order and forced component fitting.

Never load this module from search or use the known-component trials as
proposals. The placements, glyph definitions and font are frozen inputs.
"""

import csv
import json
from collections import Counter, defaultdict
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from crown_missing import cli, frozen, glyph, job_set, reachable, read_cases, save
from crown_retrieve import rules
from crown_search import part, unwrap
from crown_strokes import draw
from crown_usage import unicode_base


def definition(db):
    @lru_cache(maxsize=65536)
    def resolve(name):
        row = db.execute("select raw from glyph where name=?", (name,)).fetchone()
        if not row or not row[0]:
            raise ValueError("missing definition " + name)
        return row[0]

    def tree(raw):
        deps = {}

        def visit(body, stack):
            for entry in body.split("$"):
                name = part(entry)
                if name in stack:
                    raise ValueError("cyclic definition " + name)
                if not name or name in deps:
                    continue
                deps[name] = resolve(name)
                visit(deps[name], stack + (name,))

        visit(raw, ())
        return deps

    return tree


def load(args):
    if args.out.resolve() in {
        d.resolve()
        for d in (
            args.baseline,
            args.strokes,
            args.strokes / "second",
            args.usage,
            args.placed,
        )
    }:
        raise ValueError("use an independent directory for oracle diagnostics")
    args.out.mkdir(parents=True, exist_ok=True)
    db, excluded, rows = frozen(args)
    with closing(db):
        return records_for(args, db, rows), excluded


def records_for(args, db, rows):
    jobs = list(job_set(args, rows))
    with (args.placed / "natural-audit.tsv").open() as f:
        audit = list(csv.DictReader(f, delimiter="\t"))
    if [(j["id"], rows[j["id"]]["cp"], rows[j["id"]]["group"]) for j in jobs] != [
        (a["id"], a["cp"], a["corpus"]) for a in audit
    ]:
        raise ValueError("placement population changed")
    changes = {r["id"]: r for r in read_cases(args.placed / "natural-changes.jsonl")}
    if set(changes) != {a["id"] for a in audit if a["changed"] == "True"}:
        raise ValueError("missing placement decisions")
    tree = definition(db)
    records = []
    for j, a in zip(jobs, audit):
        name = j["id"]
        row = rows[name]
        if row["group"] == "gj":
            continue
        proposed = changes.get(name, j)
        if (j["gid"], j["src"]) != (proposed["gid"], proposed["src"]):
            raise ValueError("source changed " + name)
        before = reachable(j)
        after = reachable({**j, "kage": proposed["kage"], "deps": proposed["deps"]})
        raw = glyph(db, name)
        root = raw.split("$")
        if len(root) != 2 or not all(part(e) for e in root):
            raise ValueError("unexpected root " + name)
        lower = part(root[1])
        if unicode_base(lower) != f"u{ord(row['target']):x}":
            raise ValueError("wrong lower identity " + name)
        body = glyph(db, lower)
        entries = body.split("$")
        pair = len(entries) == 2 and all(part(e) for e in entries)
        names = [part(e) for e in entries] if pair else []
        kind = (
            "different_tree"
            if not pair
            else "encoded"
            if all(unicode_base(n) for n in names)
            else "other_names"
        )
        if (kind == "encoded") != (a["comparable"] == "True"):
            raise ValueError("definition changed " + name)
        known = {
            **j,
            "kage": raw,
            "deps": tree(raw),
            "oracle": {"body": body} if pair else {},
        }
        records.append(
            {
                "id": name,
                "cp": row["cp"],
                "kind": kind,
                "prior": a,
                "before": before,
                "after": after,
                "original_names": row["parts"][1:],
                "truth_names": names,
                "truth": known,
                "body": body,
                "expected": row["fit"]["quality"]["iou"],
                "original": row["fit"]["image"],
                "reference": row["fit"]["reference"],
            }
        )
    return records


def render(args, group, jobs):
    print(group, len(jobs), flush=True)
    data = draw(args, [{"oracle": {}, **j} for j in jobs], oracle=True)
    save(args.out / (group + ".jsonl"), data)
    return {r["id"]: r for r in data}


def geometry(args, cases):
    before = render(args, "before", [r["before"] for r in cases])
    after = render(
        args, "changed", [r["after"] for r in cases if r["prior"]["changed"] == "True"]
    )
    truth = render(args, "definition", [r["truth"] for r in cases])
    for r in cases:
        i = r["id"]
        draft = before[i]["result"]
        if draft["image"] != r["original"] or draft["iou"] != r["expected"]:
            raise ValueError("cannot reproduce draft " + i)
        if any(
            t[i]["reference"] != r["reference"]
            for t in (before, truth, after)
            if i in t
        ):
            raise ValueError("reference changed " + i)
        if i in after and float(r["prior"]["after"]) != after[i]["result"]["iou"]:
            raise ValueError("placement changed " + i)
    return tuple({i: v["result"] for i, v in a.items()} for a in (before, after, truth))


def alignment(r, b, a, d):
    if r["kind"] != "encoded":
        return r["kind"], []
    if r["prior"]["searchable"] != "True":
        return "outside", []
    return orient(r, b, a, d)


def orient(r, b, a, d):
    if not all(x.get("roles") for x in (b, a, d)):
        return "ambiguous", []
    if b["roles"] != a["roles"]:
        return "moved", []
    if set(b["roles"]) != set(d["roles"]):
        return "axis", []
    order = [d["roles"].index(k) for k in a["roles"]]
    return ("same" if order == [0, 1] else "reversed"), [
        r["truth_names"][k] for k in order
    ]


def parts(job):
    return [part(e) for e in job["kage"].split("$")[1:]]


def experiment(r, a, aligned, arm):
    job = r["after"]
    if arm == "refine":
        return {**job, "oracle": {"refine": True}}
    crown = job["kage"].split("$")[0]
    deps = job["deps"].copy()
    if arm in ("forced", "tree"):
        for name, raw in r["truth"]["deps"].items():
            if deps.setdefault(name, raw) != raw:
                raise ValueError("conflicting definitions " + name)
    if arm == "tree":
        body = r["truth"]["kage"].split("$")[1]
        request = r["truth"]["oracle"]
    elif arm in ("control", "forced"):
        names = aligned if arm == "forced" else parts(job)
        if len(names) != 2 or not all(names):
            raise ValueError("invalid children")
        body = "$".join("99:0:0:0:0:200:200:" + name for name in names)
        request = {"anchors": a["bounds"]}
    else:
        raise ValueError("unknown trial " + arm)
    return reachable(
        {**job, "kage": crown + "$" + body, "deps": deps, "oracle": request}
    )


def trials(args, cases, b, p, d):
    targets = {}
    for r in cases:
        i = r["id"]
        a = p.get(i, b[i])
        _, aligned = alignment(r, b[i], a, d[i])
        if aligned:
            targets[i] = r, a, aligned
    arms = {}
    control = {}
    for arm in ("tree", "control", "forced", "refine"):
        jobs = {i: experiment(*v, arm) for i, v in targets.items()}
        if arm == "control":
            control = jobs
        run = [j for i, j in jobs.items() if arm != "forced" or j != control[i]]
        data = render(args, arm, run)
        if any(j["reference"] != targets[i][0]["reference"] for i, j in data.items()):
            raise ValueError("reference changed in " + arm)
        result = {i: v["result"] for i, v in data.items()}
        if arm == "forced":
            # Identical component names, dependencies, boxes, and reference.
            result = {**arms["control"], **result}
            replay = [
                {**j, "kage": result[i]["kage"], "oracle": {}} for i, j in jobs.items()
            ]
            check = render(args, "replay", replay)
            for i, v in check.items():
                if (
                    result[i] != v["result"]
                    or targets[i][0]["reference"] != v["reference"]
                ):
                    raise ValueError("cannot replay " + i)
        arms[arm] = result
    return arms


def aliases(name, deps):
    """Follow only full-canvas identity references. Keep version pins in the chain."""
    seen = set()
    while name and name not in seen:
        yield name
        seen.add(name)
        raw = deps.get(name, "")
        child = part(raw)
        if not child or unwrap(raw, {child: "!"}) != "!":
            break
        name = child


def family(name, deps):
    return next((code for n in aliases(name, deps) if (code := unicode_base(n))), None)


def same_alias(x, deps, y, truth):
    # An encoded name can itself redirect to another encoded name.
    # Ignore pins here only for family attribution, never for rendering.
    left = {n.split("@")[0] for n in aliases(x, deps)}
    return any(n.split("@")[0] in left for n in aliases(y, truth))


def classify(r, key, aligned):
    job = r[key]
    refs = parts(job)
    deps = job["deps"]
    truth = r["truth"]["deps"]
    result = []
    for k, (x, y) in enumerate(zip(refs, aligned)):
        edited = x.startswith("local-stroke-")
        source = r["original_names"][k] if edited else x
        base = family(source, deps)
        code = family(y, truth)
        raw = unwrap(deps[x], deps) == unwrap(truth[y], truth)
        tag = "different"
        if x == y:
            if not raw:
                raise ValueError("definition conflict " + x)
            tag = "exact"
        elif raw and (not base or not code or base == code):
            tag = "same_body"
        elif edited and source == y:
            tag = "edited"
        elif base != code and same_alias(source, deps, y, truth):
            tag = "alias_version"
        elif not base or not code:
            tag = "unknown"
        elif base == code:
            if edited:
                tag = "edited"
            elif not unicode_base(x):
                tag = "alias"
            elif x.split("@")[0] == y.split("@")[0]:
                tag = "version"
            else:
                tag = "variant"
        result.append(
            {
                "tag": tag,
                "source": source,
                "base": base,
                "code": code,
                "literal": bool(code and unicode_base(source) == code),
                "matched": tag not in ("unknown", "different"),
                "same_body": raw,
            }
        )
    return result


def verdict(slots):
    if not slots:
        return "excluded"
    if any(s["tag"] == "different" for s in slots):
        return "different"
    if any(s["tag"] == "unknown" for s in slots):
        return "unknown"
    return "match"


def improves(test, base):
    return all(test[k] - base[k] >= 0.003 for k in ("iou", "high"))


def warnings(test, base):
    flags = []
    for group in ("links", "topology"):
        flags.extend(k for k, v in test[group].items() if v > base[group][k])
    for field in ("pairs", "pairs256"):
        if not set(map(tuple, test[field])) <= set(map(tuple, base[field])):
            flags.append(field)
    if test.get("roles") != base.get("roles"):
        flags.append("roles")
    return flags


def one_job(r, a, aligned, slot, arm):
    forced = arm.endswith("forced")
    trial = experiment(r, a, aligned, "forced" if forced else "control")
    entries = r["after"]["kage"].split("$")
    entries[slot] = trial["kage"].split("$")[slot]
    return reachable(
        {
            **trial,
            "id": r["id"] + "-" + str(slot),
            "kage": "$".join(entries),
            "deps": {**r["after"]["deps"], **trial["deps"]},
            "oracle": {
                "slot": slot,
                "move_sibling": arm.startswith("free"),
                "anchors": a["bounds"],
            },
        }
    )


def singles(args, cases, b, p, d):
    work = {}
    for r in cases:
        i = r["id"]
        a = p.get(i, b[i])
        _, aligned = alignment(r, b[i], a, d[i])
        for k, s in enumerate(classify(r, "after", aligned), 1):
            if s["tag"] == "different":
                work[i + "-" + str(k)] = (r, a, aligned, k)
    result = {key: {} for key in work}
    for arm in ("fixed_control", "fixed_forced", "free_control", "free_forced"):
        jobs = [one_job(*v, arm) for v in work.values()]
        data = render(args, arm, jobs)
        replay = render(
            args,
            arm + "-replay",
            [
                {**j, "kage": data[j["id"]]["result"]["kage"], "oracle": {}}
                for j in jobs
            ],
        )
        if replay != data:
            raise ValueError("cannot reproduce " + arm)
        for key, t in data.items():
            r, a, aligned, k = work[key]
            got = t["result"]
            if t["reference"] != r["reference"]:
                raise ValueError("reference changed " + key)
            old = a["kage"].split("$")
            new = got["kage"].split("$")
            if (
                new[0] != old[0]
                or part(new[3 - k]) != part(old[3 - k])
                or (arm.startswith("fixed") and new[3 - k] != old[3 - k])
            ):
                raise ValueError("frozen component changed " + key)
            if part(new[k]) != (
                aligned[k - 1] if arm.endswith("forced") else part(old[k])
            ):
                raise ValueError("changed wrong component " + key)
            result[key][arm] = got
    return result


def outcome(test, base, *controls):
    gain = all(improves(test, old) for old in (base, *controls))
    return (
        "flagged" if gain and warnings(test, base) else "clear" if gain else "no_gain"
    )


def flatten(result):
    return {
        k + suffix: x[m]
        for k, x in result.items()
        for suffix, m in (("_128", "iou"), ("_256", "high"))
    }


def join(words):
    return " ".join(words or [])


def count(rows, key):
    return dict(Counter(row[key] for row in rows))


def summarize(rows):
    totals = {
        "n": len(rows),
        "base_characters": len({r["cp"].split("_")[0] for r in rows}),
    }
    if rows:
        totals["means"] = {
            k: sum(r[k] for r in rows) / len(rows)
            for k in rows[0]
            if k.endswith(("_128", "_256"))
        }
        for k in ("paired", "stronger", "placement", "fixed", "free", "stage"):
            if k in rows[0]:
                totals[k] = count(rows, k)
    return totals


def write_table(path, rows):
    with path.open("w", newline="") as f:
        if rows:
            writer = csv.DictWriter(
                f,
                fieldnames=list(dict.fromkeys(k for v in rows for k in v)),
                delimiter="\t",
            )
            writer.writeheader()
            writer.writerows(rows)


def intern_images(cards):
    # Reuse identical tiles in the standalone comparison page.
    images = {}
    for card in cards:
        for tile in [card, *card["slots"]]:
            for key, png in tile["images"].items():
                tile["images"][key] = images.setdefault(png, len(images))
    return list(images)


def describe(r, b, a, d, arms, one):
    i = r["id"]
    prior = r["prior"]
    reason, aligned = alignment(r, b, a, d)
    before = classify(r, "before", aligned)
    after = classify(r, "after", aligned)
    row = {
        "id": i,
        "cp": r["cp"],
        "layout": reason,
        "prior_match": prior["prior_match"],
        "prior_action": prior["joint"],
        "prior_roles": join(b.get("roles")),
        "roles": join(a.get("roles")),
        "definition_roles": join(d.get("roles")),
        "original": join(parts(r["before"])),
        "proposed": join(parts(r["after"])),
        "defined": join(r["truth_names"]),
        "aligned": join(aligned),
        "before": verdict(before),
        "after": verdict(after),
        "before_tags": join(s["tag"] for s in before),
        "tags": join(s["tag"] for s in after),
    }
    panels = {"before": b, "after": a, "definition": d}
    if reason == "other_names":
        # Secondary analysis only. Do not change the previous population.
        _, extra = orient(r, b, a, d)
        row["supplement"] = verdict(classify(r, "after", extra))
    slot_rows = []
    slot_panels = []
    if aligned:
        for stage, slots in (("before", before), ("after", after)):
            for label in ("literal", "matched", "same_body"):
                row[stage + "_" + label] = sum(s[label] for s in slots)
            row[stage + "_exact"] = sum(s["tag"] == "exact" for s in slots)
        row["action"] = "hold"
        if prior["changed"] == "True":
            s = after[int(prior["changed_slot"]) - 1]
            row["action"] = (
                "both"
                if row["after"] == "match"
                else "partial"
                if s["matched"]
                else s["tag"]
            )
        panels.update({k: results[i] for k, results in arms.items()})
        forced = panels["forced"]
        row.update(
            paired=outcome(forced, panels["control"]),
            stronger=outcome(forced, a, panels["control"], panels["refine"]),
            placement=outcome(panels["refine"], a),
            flags=join(warnings(forced, a)),
        )
        for k, s in enumerate(after, 1):
            if s["tag"] != "different":
                continue
            z = one[i + "-" + str(k)]
            trial = {
                "id": i,
                "cp": r["cp"],
                "slot": k,
                "role": a["roles"][k - 1],
                "source": s["source"],
                "target": aligned[k - 1],
                "stage": prior[f"slot{k}_stage"],
                "action": row["action"],
            }
            for mode in ("fixed", "free"):
                fit = z[mode + "_forced"]
                trial[mode] = outcome(fit, a, z[mode + "_control"])
                trial[mode + "_flags"] = join(warnings(fit, a))
            trial.update(flatten({"after": a, **z}))
            slot_rows.append(trial)
            slot_panels.append(
                {**trial, "images": {name: x["image"] for name, x in z.items()}}
            )
    row.update(flatten(panels))
    card = {
        **row,
        "reference": r["reference"],
        "images": {k: x["image"] for k, x in panels.items()},
        "slots": slot_panels,
        "body": r["body"],
    }
    return row, slot_rows, card


def dictionary_job(job, current, slot, donor, key):
    """Only the existing catalog supplies the shape. No hidden definitions."""
    deps = job["deps"].copy()
    for name, raw in donor["deps"].items():
        if deps.setdefault(name, raw) != raw:
            raise ValueError("conflicting catalog entry " + name)
    entries = job["kage"].split("$")
    entries[slot] = "99:0:0:0:0:200:200:" + donor["name"]
    return reachable(
        {
            **job,
            "id": key,
            "kage": "$".join(entries),
            "deps": deps,
            "oracle": {"slot": slot, "anchors": current["bounds"]},
        }
    )


def dictionary_test(args, cases, b, p, one, single, excluded, cards):
    # Only the family and role are supplied. Count any successful candidate
    # once per slot. This does not test whether search would find or pick it.
    catalog = json.loads((args.placed / "catalog.json").read_text())
    _, _, known = rules(catalog)
    by_role = defaultdict(list)
    for idx, donor in enumerate(catalog):
        by_role[unicode_base(donor["name"]), donor["role"]].append((idx, donor))
    rows = {r["id"]: r for r in cases}
    panels = {(z["id"], z["slot"]): z for card in cards for z in card["slots"]}
    plans = {}
    for t in single:
        i, k = t["id"], t["slot"]
        base = unicode_base(t["target"])
        group = by_role[base, t["role"]]
        active = any(idx in known for idx, _ in group)
        if active != (t["stage"] != "no_family"):
            raise ValueError("catalog differs from prior audit " + i)
        t["pool"] = (
            "active"
            if active
            else "rare"
            if group
            else "excluded"
            if base in excluded
            else "absent"
        )
        t["catalog_clear"] = False
        panels[i, k].update(pool=t["pool"], donors=[])
        for idx, donor in group:
            if base in excluded or any(
                unicode_base(n) in excluded for n in donor["deps"]
            ):
                raise ValueError("excluded component in catalog")
            key = f"{i}-{k}-{idx}"
            job = dictionary_job(rows[i]["after"], p.get(i, b[i]), k, donor, key)
            plans[key] = (job, t, donor)
    data = render(args, "dictionary", [v[0] for v in plans.values()])
    replay = render(
        args,
        "dictionary-replay",
        [
            {**job, "oracle": {}, "kage": data[key]["result"]["kage"]}
            for key, (job, _, _) in plans.items()
        ],
    )
    if replay != data:
        raise ValueError("cannot replay catalog trials")
    audit = []
    for key, (job, t, donor) in plans.items():
        i, k = t["id"], t["slot"]
        a = p.get(i, b[i])
        fit = data[key]["result"]
        old = a["kage"].split("$")
        new = fit["kage"].split("$")
        if (
            data[key]["reference"] != rows[i]["reference"]
            or old[0] != new[0]
            or old[3 - k] != new[3 - k]
            or parts(fit) != parts(job)
        ):
            raise ValueError("invalid dictionary replay " + key)
        status = outcome(fit, a, one[f"{i}-{k}"]["fixed_control"])
        t["catalog_clear"] |= status == "clear"
        audit.append(
            {
                "id": i,
                "slot": k,
                "pool": t["pool"],
                "name": donor["name"],
                "support": donor["support"],
                "outcome": status,
                "flags": join(warnings(fit, a)),
                **flatten({"fit": fit}),
            }
        )
        panel = panels[i, k]
        panel["donors"].append(audit[-1])
        name = "option" + str(len(panel["donors"]))
        panel["images"][name] = fit["image"]
        panel.update(flatten({name: fit}))
    write_table(args.out / "donors.tsv", audit)
    coverage = {}
    for mode in ("active", "rare", "absent", "excluded"):
        items = [t for t in single if t["pool"] == mode]
        coverage[mode] = {
            "slots": len(items),
            "clear": sum(t["catalog_clear"] for t in items),
            "overlap": sum(t["catalog_clear"] and t["fixed"] == "clear" for t in items),
            "fixed_clear": sum(t["fixed"] == "clear" for t in items),
        }
    return coverage


def report(args, cases, b, p, d, arms, one, excluded):
    audit = []
    single = []
    cards = []
    for r in cases:
        i = r["id"]
        row, slots, card = describe(r, b[i], p.get(i, b[i]), d[i], arms, one)
        audit.append(row)
        single.extend(slots)
        cards.append(card)
    if len(single) != len(one):
        raise ValueError("incomplete slot audit")
    included = [r for r in audit if r["aligned"]]
    if any(len(group) != len(included) for group in arms.values()):
        raise ValueError("incomplete paired trial")
    groups = {
        "all": included,
        "initial_differences": [r for r in included if r["before"] == "different"],
        "remaining": [r for r in included if r["after"] == "different"],
        "held": [
            r for r in included if r["after"] == "different" and r["action"] == "hold"
        ],
        "unknown": [r for r in included if r["after"] == "unknown"],
        "same_family": [r for r in included if r["after"] == "match"],
        "same_name": [r for r in included if r["after_exact"] == 2],
        "variants": [
            r for r in included if r["after"] == "match" and r["after_exact"] != 2
        ],
    }
    slots = {
        "all": single,
        "fixed_clear": [r for r in single if r["fixed"] == "clear"],
        "free_clear": [r for r in single if r["free"] == "clear"],
    }
    for stage in sorted({r["stage"] for r in single}):
        slots[stage] = [r for r in single if r["stage"] == stage]
    coverage = dictionary_test(args, cases, b, p, one, single, excluded, cards)
    with (args.placed / "natural-audit.tsv").open() as f:
        gj = [r for r in csv.DictReader(f, delimiter="\t") if r["corpus"] == "gj"]
    summary = {
        "catalog": coverage,
        "mj": len(cases),
        "gj_excluded": len(gj),
        "gj_changes": sum(r["changed"] == "True" for r in gj),
        "mj_changes": len(p),
        "layout": count(audit, "layout"),
        "other_names": count([r for r in audit if "supplement" in r], "supplement"),
        "actions": count(included, "action"),
        "initial_actions": count(groups["initial_differences"], "action"),
        "groups": {k: summarize(v) for k, v in groups.items()},
        "slots": {k: summarize(v) for k, v in slots.items()},
        "fixed_only": sum(
            r["fixed"] == "clear" and r["free"] != "clear" for r in single
        ),
        "free_only": sum(
            r["free"] == "clear" and r["fixed"] != "clear" for r in single
        ),
    }
    for stage, key in (("before", "before_tags"), ("after", "tags")):
        summary[stage] = {"verdict": count(included, stage)}
        for label in ("literal", "exact", "same_body"):
            summary[stage][label] = count(included, stage + "_" + label)
        summary[stage]["children"] = dict(
            Counter(x for r in included for x in r[key].split())
        )
    write_table(args.out / "audit.tsv", audit)
    write_table(args.out / "single.tsv", single)
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
    )
    template = Path(__file__).with_suffix(".html").read_text()
    images = intern_images(cards)
    data = json.dumps(
        {"summary": summary, "cards": cards, "images": images},
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    (args.out / "index.html").write_text(template.replace("{{results}}", data))
    print(
        len(included),
        "aligned,",
        len(single),
        "differing slots,",
        len(slots["fixed_clear"]),
        "clear with sibling fixed",
    )


def main():
    args = cli(oracle=True)
    cases, excluded = load(args)
    b, p, d = geometry(args, cases)
    arms = trials(args, cases, b, p, d)
    one = singles(args, cases, b, p, d)
    report(args, cases, b, p, d, arms, one, excluded)


if __name__ == "__main__":
    main()
