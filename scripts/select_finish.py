#!/usr/bin/env python3
"""Choose a verified subset of the combined Book pen, optionally across weights.

Read the results of three independent format-1 reviews. Preserve a complete
IVS family at a time. Choose between real, printed proposals. There is no
averaging or modification of geometry. No specimen or contact sheet is needed.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from finish_plan import examine, glyphs, identity, pairs, read, require, save

PENS = {
    "BookCombined": ("joint", "book-combined"),
    "BookFrame": ("frame", "book-frame"),
    "Book": ("family", "book"),
}
BASE = {"-light": "light", "": "current", "-medium": "medium"}
CUT = {"-light": "Light", "": "Regular", "-medium": "Medium"}
SURFACES = ("", "-ttf", "-otf")


def bind(path):
    return sha256(path.read_bytes()).hexdigest()


def cohort(paired, names):
    """The same KAGE root can appear in more than one IVS family."""
    lookup = {}

    def locate(t):
        parent = lookup.setdefault(t, t)
        while lookup[parent] != parent:
            parent = lookup[parent]
        lookup[t] = parent
        return parent

    for a, b in paired:
        require(a in names and b in names, "missing variation root")
        x, y = locate(a), locate(b)
        if x != y:
            lookup[max(x, y)] = min(x, y)
    result = defaultdict(list)
    for k in sorted(names):
        result[locate(k)].append(k)
    return list(result.values())


def locations(root, suffix):
    entries = {
        "Original": BASE[suffix],
        **{k: tag + suffix for k, (_, tag) in PENS.items()},
    }
    return {k: root / "audit" / "next" / v for k, v in entries.items()}


def surface(path, side):
    return path.parent.with_name(path.parent.name + side) / path.name


def load_review(root, pen, suffix, stacks):
    kind, slug = PENS[pen]
    label = slug + suffix
    directory = root / "plans" / kind
    p = directory / (label + ".json")
    plan = read(p)
    report = read(directory / (label + "-check.json"))
    require(
        report["verified"] and report["sha256"] == bind(p) and plan["format"] == 1,
        "unverified " + label,
    )
    require(
        plan["optical"]
        == {"finish": pen, "response": "Balanced", "weight": CUT[suffix]},
        "wrong pen " + label,
    )
    require(
        plan["optical"] == report["optical"] and len(report["audits"]) == 3,
        "incomplete " + label,
    )
    for level, s in enumerate(SURFACES):
        for stage, name in enumerate(("Original", pen)):
            info = read(surface(stacks[name], s) / "quality_drawing.json")
            check = report["audits"][level]["measurements"][stage]
            require(
                info["compiled"] == check["compiled"],
                "different printed source " + label,
            )
    checked = read(directory / "grids" / (label + ".json"))
    require(
        not checked["names"] and len(checked["checks"]) >= 3,
        "unverified raster grid " + label,
    )
    require(
        checked["files"]
        == [
            report["audits"][j]["measurements"][i]["compiled"]["gj"]
            for i in (0, 2)
            for j in (1, 2)
        ],
        "wrong print grid " + label,
    )
    return plan


def input_tables(root, suffix):
    stacks = locations(root, suffix)
    approved = {pen: load_review(root, pen, suffix, stacks)["allow"] for pen in PENS}
    before = read(stacks["Original"] / "quality_stamps.json")
    tables = {}
    for pen, allow in approved.items():
        rows = read(stacks[pen] / "quality_stamps.json")
        require(rows.keys() == before.keys(), "different roots")
        for name, value in rows.items():
            if not value:
                require(not before[name] and name not in allow, "missing pen")
                continue
            require(
                value["input"] == before[name]["input"]
                and value["status"] == "unfiltered",
                "inconsistent drawing",
            )
            if name in allow:
                require(allow[name] == value["proposal"], "unapproved drawing")
        # None is held. Every IVS member, including unchanged ones, must
        # have a positive vote in the previous format-1 selection.
        tables[pen] = {
            n: [stamp, bool(rows[n]["changed"]), 0, 0] for n, stamp in allow.items()
        }
    for side in SURFACES[1:]:
        forms = [glyphs(surface(path, side)) for path in stacks.values()]
        found = set()
        for series in zip(*forms, strict=True):
            ref, *trials = series
            name = ref["name"]
            if not ref["valid"] and name not in before:
                require(all(not other["valid"] for other in trials), "invalid space")
                continue
            require(name not in found, "duplicate glyph")
            found.add(name)
            for pen, row in zip(PENS, trials, strict=True):
                require(identity(ref) == identity(row), "reference mismatch " + name)
                if name not in tables[pen]:
                    continue
                # Count improvements after file export. The eligibility
                # gate in finish_plan always precedes this preference.
                record = tables[pen][name]
                record[2] += int(bool(ref["regions"])) - int(bool(row["regions"]))
                record[3] += sum(ref["junctions"]) - sum(row["junctions"])
                require(
                    min(record[2:]) >= 0, "unexpected regression in accepted proposal"
                )
        require(found == before.keys(), "missing proof roots")
    return tables


def choose(cuts, group, veto):
    """No weaker condition can pay for a missing approval."""
    if not veto.isdisjoint(group):
        return "Original"
    best = None
    winner = "Original"
    for pen in PENS:
        if any(name not in cut[pen] for cut in cuts for name in group):
            continue
        rows = [cut[pen][name] for cut in cuts for name in group]
        # Prefer restorations of connectivity, then closed gaps, then
        # the intended finish (Combined before Frame before Book).
        rank = (sum(q[2] for q in rows), sum(q[3] for q in rows))
        if any(q[1] for q in rows) and (best is None or rank > best):
            best = rank
            winner = pen
    return winner


def compose(tables, groups, declined, shared):
    results = {}
    for suffix, cuts in tables.items():
        allow = {}
        subset = {}
        counts = Counter()
        for members in groups:
            options = list(tables.values()) if shared else [cuts]
            pen = choose(options, members, declined)
            if pen == "Original":
                continue
            for name in members:
                stamp, changed, _, _ = cuts[pen][name]
                if pen != "BookCombined":
                    subset[name] = pen
                allow[name] = stamp
                if changed:
                    counts[pen] += 1
        results[suffix] = (
            {
                "format": 2,
                "optical": {
                    "finish": "BookCombined",
                    "response": "Balanced",
                    "weight": CUT[suffix],
                },
                "allow": allow,
                "subset": subset,
            },
            dict(counts),
        )
    return results


def select(root, target, suffixes, block, shared):
    veto = set()
    for path in block:
        extra = read(path)
        require(not extra.get("bases"), "provide all affected names")
        veto.update(extra["names"])
    tables = {}
    basis = None
    for suffix in suffixes:
        print("checking", CUT[suffix], flush=True)
        base = locations(root, suffix)["Original"]
        labels = set(read(base / "quality_stamps.json"))
        bindings = set(pairs(base))
        require(basis is None or basis == (labels, bindings), "different families")
        basis = labels, bindings
        tables[suffix] = input_tables(root, suffix)
    labels, links = basis
    require(veto <= labels, "unknown veto root")
    groups = cohort(((p[3], p[6]) for p in links), labels)
    cases = compose(tables, groups, veto, shared)
    summaries = {}
    for suffix, (plan, counts) in cases.items():
        label = "book-combined" + suffix
        filename = target / (label + ".json")
        save(filename, plan)
        summaries[label] = {
            "counts": counts,
            "changed": sum(counts.values()),
            "allowed": len(plan["allow"]),
            "sha256": bind(filename),
        }
        print(label, summaries[label], flush=True)
    save(
        target / "sources.json",
        {"commonAcrossWeights": shared, "reports": summaries, "held": sorted(veto)},
    )


def verify(root, kind, suffix):
    label = "book-combined" + suffix
    stacks = locations(root, suffix)
    plan_dir = root / "plans" / kind
    path = plan_dir / (label + ".json")
    result = read(path)
    summary = read(plan_dir / "sources.json")["reports"][label]
    require(summary["sha256"] == bind(path), "different policy")
    actual = root / "audit" / kind / label
    checked = read(actual / "quality_drawing.json")
    applied = checked.get("finish_plan")
    require(
        checked["optical"] == result["optical"]
        and applied
        and applied["sha256"] == bind(path)
        and not applied["stale"],
        "wrong finish plan",
    )
    trial = read(stacks["BookCombined"] / "quality_stamps.json")
    choices = result["subset"]
    allow = result["allow"]

    def pen(name):
        return choices.get(name, "BookCombined") if name in allow else "Original"

    observed = read(actual / "quality_stamps.json")
    require(
        trial.keys() == observed.keys() and allow.keys() <= observed.keys(),
        "missing stamp",
    )
    for key in PENS:
        stamps = (
            trial
            if key == "BookCombined"
            else read(stacks[key] / "quality_stamps.json")
        )
        permitted = load_review(root, key, suffix, stacks)
        for name in allow:
            if pen(name) != key:
                continue
            require(
                permitted["allow"].get(name) == allow[name] == stamps[name]["proposal"],
                "wrong permission",
            )
            require(
                observed[name] == {**stamps[name], "status": "applied"},
                "wrong selected stamps",
            )
    for name, item in trial.items():
        if name not in allow and item:
            require(observed[name] == {**item, "status": "held"}, "wrong hold")
    baseline = read(stacks["Original"] / "quality_drawing.json")
    volumes = {}
    for side in SURFACES:
        folder = surface(actual, side)
        controls = {name: surface(src, side) for name, src in stacks.items()}
        # Validate all records as well as all selectors. File-level ink
        # statistics alone cannot detect substitution of two similar drawings.
        comparisons = [glyphs(v) for v in controls.values()]
        for series in zip(glyphs(folder), *comparisons, strict=True):
            row, *options = series
            expected = options[list(controls).index(pen(row["name"]))]
            require(expected == row, "unexpected mixed glyph " + row["name"])
        ivs = {k: pairs(folder) for k, folder in controls.items()}
        pairs_out = pairs(folder)
        require(
            all(pairs_out.keys() == v.keys() for v in ivs.values()), "mixed repertoire"
        )
        for key, row in pairs_out.items():
            want = pen(key[3])
            require(want == pen(key[6]), "split IVS family")
            require(row == ivs[want][key], "unexpected mixed variant")
        veto = defaultdict(set)
        v = examine(
            [controls["Original"], folder],
            False,
            veto,
            defaultdict(set),
            None,
            set(),
            baseline,
        )
        require(
            not any(d - {"invalid"} for d in veto.values()), "new warning after mixing"
        )
        volumes[side[1:] or "engine"] = v["measurements"]
    check = read(plan_dir / "grids" / (label + ".json"))
    require(
        len(check["checks"]) >= 3
        and not check["names"]
        and check["files"]
        == [volumes[k][i]["compiled"]["gj"] for i in (0, 1) for k in ("ttf", "otf")],
        "invalid grid review",
    )
    for ext in ("ttf", "otf"):
        compiled = volumes[ext][-1]["compiled"]
        stack = read(root / "fonts" / kind / (label + "-" + ext + ".json"))
        require(
            stack["finish_plan"]["sha256"] == bind(path)
            and not stack["finish_plan"]["stale"]
            and stack["optical"] == result["optical"],
            "stale font",
        )
        printed = {
            bind(root / "fonts" / kind / Path(f["ttf_path"]).name)
            for f in stack["volumes"]
        }
        require(printed == set(compiled.values()), "font does not match readback")
        require(len(compiled) == len(stack["volumes"]) == 2, "missing volume")
    record = {**summary, "measurements": volumes, "verified": True}
    save(plan_dir / (label + "-check.json"), record)
    print(
        label,
        "verified",
        [(k, r[0]["with_regions"], r[1]["with_regions"]) for k, r in volumes.items()],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("kind", choices=["subset", "common", "pilot", "press"])
    parser.add_argument("--hold", type=Path, action="append", default=[])
    parser.add_argument("--verify", choices=list(BASE.values()))
    options = parser.parse_args()
    if options.kind == "press":
        require(
            options.verify and not options.hold,
            "create a press plan with press_proof.py",
        )
    if options.verify:
        verify(
            options.root,
            options.kind,
            next(k for k, v in BASE.items() if v == options.verify),
        )
    else:
        select(
            options.root,
            options.root / "plans" / options.kind,
            [""] if options.kind == "pilot" else BASE,
            options.hold,
            options.kind == "common",
        )
