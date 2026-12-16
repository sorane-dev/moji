#!/usr/bin/env python3
"""Hold complete IVS and weight families after the larger-grid readbacks.

Prepare from the subset run, never from a single proof or specimen. The
second pass must rebuild, read back, and check the files actually emitted.
A hold is monotone: it can remove a decision but can never grant a new one.
"""

import argparse
from collections import Counter
from pathlib import Path

from finish_plan import glyphs, pairs, read, require, save
from select_finish import BASE, CUT, PENS, bind, cohort

FORMATS = ("ttf", "otf")
GRIDS = ([256, 0.0], [384, 0.25], [512, 0.5])


def key(suffix):
    return "book-combined" + suffix


def reviewed(root, policy, suffix):
    base = root / "plans" / policy
    path = base / (key(suffix) + ".json")
    plan = read(path)
    report = read(base / (key(suffix) + "-check.json"))
    require(
        report["verified"] and report["sha256"] == bind(path), "unverified selection"
    )
    require(
        plan["format"] == 2
        and plan["optical"]
        == {"finish": "BookCombined", "response": "Balanced", "weight": CUT[suffix]},
        "wrong cut",
    )
    require(
        read(base / "sources.json")["reports"][key(suffix)]["sha256"]
        == report["sha256"],
        "different source policy",
    )
    require(
        set(plan["subset"]) <= set(plan["allow"])
        and set(plan["subset"].values()) <= PENS.keys() - {"BookCombined"},
        "invalid permissions",
    )
    return plan, report


def warmed(audit, plan):
    counts = Counter()
    seen = set()
    for row in glyphs(audit):
        if row["valid"]:
            k = row["name"]
            require(k not in seen, "duplicate source")
            seen.add(k)
            if row["source"] == "Acgjm" or k in plan["allow"]:
                counts[row["source"]] += 1
    require(plan["allow"].keys() <= seen, "unmeasurable root")
    return seen, counts


def grid_check(meta, side, phase, expected, volume):
    require(
        meta["grid"] == [side, phase]
        and meta["counts"]["glyphs"] == expected
        and expected > 0,
        "wrong treatment grid or partial review",
    )
    stats = meta["counts"]
    for fmt in FORMATS:
        if volume == "mj":
            require(
                stats.get(fmt + "Compared", 0) + stats.get(fmt + "Same", 0) == expected,
                "incomplete MJ rasterization",
            )
            require(
                stats.get(fmt + "Reduced", 0)
                == sum(fmt in v for v in meta["reduced"].values()),
                "inconsistent repairs",
            )
        added = fmt + ("Added" if volume == "mj" else "Worse")
        require(
            stats.get(added, 0) == sum(fmt in v for v in meta["added"].values()),
            "inconsistent veto",
        )
    for count in stats.values():
        require(isinstance(count, int) and 0 <= count <= expected, "impossible count")
    for row in meta["added"].values():
        require(row and set(row) <= set(FORMATS), "unexpected format")
    return set(meta["added"])


def review_grids(root, policy, suffix, report, source, counts):
    base = root / "plans" / policy
    summary = {}
    failed = set()
    versions = set()

    def common(data, volume):
        versions.add(tuple(data["freetype"]))
        expected = [
            report["measurements"][f][stage]["compiled"][volume]
            for stage in (0, 1)
            for f in FORMATS
        ]
        require(
            data["source"] == source[volume] and data["files"] == expected,
            "mixed source or files",
        )

    for side, phase in GRIDS:
        path = base / "mj" / (BASE[suffix] + f"-{side}.json")
        data = read(path)
        common(data, "mj")
        require(
            data["sample"] == []
            and data["plan"] == report["sha256"]
            and data["policy"] == policy
            and data["cut"] == BASE[suffix],
            "wrong MJ series",
        )
        check = data["check"]
        hold = grid_check(check, side, phase, counts["Ipamj"], "mj")
        require(sorted(hold) == data["names"], "missing vetoes")
        summary[f"mj-{side}"] = {"counts": check["counts"], "sha256": bind(path)}
        failed.update(hold)
    path = base / "gj" / (key(suffix) + ".json")
    data = read(path)
    common(data, "gj")
    require(
        data["coverage"] == "all" and len(data["checks"]) == len(GRIDS),
        "incomplete GJ review",
    )
    blocked = set()
    for (side, phase), check in zip(GRIDS, data["checks"], strict=True):
        blocked.update(grid_check(check, side, phase, counts["Acgjm"], "gj"))
        summary[f"gj-{side}"] = {"counts": check["counts"], "sha256": bind(path)}
    require(sorted(blocked) == data["names"], "missing GJ vetoes")
    failed.update(blocked)
    require(len(versions) == 1, "mixed FreeType versions")
    return failed, summary, versions.pop()


def order(root, policy, reports, versions):
    result = {}
    for fmt in FORMATS:
        for vol in ("MJ", "GJ"):
            name = f"book-{vol}.{fmt}.json"
            path = root / "order" / policy / name
            row = read(path)
            want = [
                reports[k]["measurements"][fmt][-1]["compiled"][vol.lower()]
                for k in BASE
            ]
            require(
                row["format"] == 1 and row["sha256"] == want, "different weight outputs"
            )
            versions.add(tuple(row["freetype"]))
            require(
                [z["ppem"] for z in row["checks"]] == [24, 192, 512], "missing size"
            )
            result[name] = {"sha256": bind(path), "checks": []}
            for z in row["checks"]:
                require(
                    z["tested"] > 0
                    and z["empty"] >= 0
                    and z["tested"] + z["empty"] == row["metadata"]["glyphs"] - 1
                    and len(z["outliers"]) == z["equal"]
                    and not z["weightLoss"]
                    and not z["reversed"]
                    and z["ordered"] + z["equal"] == z["tested"],
                    "weight reversal",
                )
                result[name]["checks"].append(
                    {k: z[k] for k in ("ppem", "tested", "empty", "ordered", "equal")}
                )
    return result


def examine(root, policy):
    blocked = set()
    variants = None
    names = None
    versions = set()
    result = {}
    plans = {}
    reports = {}
    for suffix, cut in BASE.items():
        print("inspecting", policy, cut, flush=True)
        audit = root / "audit" / "next" / cut
        plan, report = reviewed(root, policy, suffix)
        refs = read(audit / "quality_drawing.json")["references"]
        valid, counts = warmed(audit, plan)
        flags, checks, version = review_grids(
            root, policy, suffix, report, refs, counts
        )
        require(flags <= plan["allow"].keys(), "warning outside eligible set")
        for fmt in FORMATS:
            ledger = read(root / "fonts" / policy / (key(suffix) + "-" + fmt + ".json"))
            require(
                ledger["finish_plan"]["sha256"] == report["sha256"]
                and not ledger["finish_plan"]["stale"]
                and ledger["optical"] == plan["optical"],
                "different print manifest",
            )
            printed = {
                bind(root / "fonts" / policy / Path(v["ttf_path"]).name)
                for v in ledger["volumes"]
            }
            require(
                len(printed) == 2
                and printed
                == set(report["measurements"][fmt][-1]["compiled"].values()),
                "file changed since print approval",
            )
        versions.add(version)
        links = {(v[3], v[6]) for v in pairs(audit)}
        if variants is not None:
            require(variants == links and names == valid, "different weight groups")
        variants, names = links, valid
        blocked.update(flags)
        result[cut] = {"rejected": sorted(flags), "grids": checks, "review": report}
        plans[suffix], reports[suffix] = plan, report
    weights = order(root, policy, reports, versions)
    require(len(versions) == 1, "inconsistent FreeType")
    families = cohort(variants, names)
    held = closure(families, blocked)
    return (
        plans,
        held,
        {
            "policy": policy,
            "freetype": list(versions.pop()),
            "checks": result,
            "weights": weights,
            "held": sorted(held),
            "flagged": sorted(blocked),
        },
    )


def closure(families, blocked):
    held = {
        name
        for members in families
        if not blocked.isdisjoint(members)
        for name in members
    }
    require(blocked <= held, "unknown failures")
    return held


def prune(plan, held):
    return {
        **plan,
        **{
            k: {n: v for n, v in plan[k].items() if n not in held}
            for k in ("allow", "subset")
        },
    }


def filtered(root, plans, held):
    for suffix, prior in plans.items():
        trial = prune(prior, held)
        stamps = read(root / "audit/subset" / key(suffix) / "quality_stamps.json")
        counts = Counter()
        for name, digest in trial["allow"].items():
            stamp = stamps[name]
            require(
                stamp["proposal"] == digest and stamp["status"] == "applied",
                "unverified source ink",
            )
            if stamp["changed"]:
                counts[trial["subset"].get(name, "BookCombined")] += 1
        yield (
            key(suffix),
            trial,
            {
                "allowed": len(trial["allow"]),
                "changed": sum(counts.values()),
                "counts": counts,
            },
        )


def prepare(root):
    folder = root / "plans/press"
    require(not folder.exists(), "choose a fresh policy folder")
    plans, held, data = examine(root, "subset")
    records = {}
    for label, plan, record in filtered(root, plans, held):
        path = folder / (label + ".json")
        save(path, plan)
        records[label] = {**record, "sha256": bind(path)}
    earlier = set(read(root / "plans/subset/sources.json")["held"])
    save(folder / "first-pass.json", data)
    sources = {
        "commonAcrossWeights": False,
        "reports": records,
        "held": sorted(earlier | held),
        "evidence": bind(folder / "first-pass.json"),
    }
    save(folder / "sources.json", sources)
    print(
        "readback warnings",
        len(data["flagged"]),
        "whole-family holds",
        len(held),
        "accepted",
        {k: v["changed"] for k, v in records.items()},
    )


def verify(root):
    folder = root / "plans/press"
    target = folder / "verified.json"
    require(not target.exists(), "choose a fresh report")
    prior, held, raw = examine(root, "subset")
    live, errors, actual = examine(root, "press")
    require(not errors, "new printed warning after veto")
    record = read(folder / "sources.json")
    earlier = set(read(root / "plans/subset/sources.json")["held"])
    require(record["held"] == sorted(held | earlier), "incomplete hold log")
    require(
        bind(folder / "first-pass.json") == record["evidence"]
        and raw == read(folder / "first-pass.json"),
        "changed selection evidence",
    )
    require(actual["freetype"] == raw["freetype"], "different FreeType version")
    for suffix, (label, expected, totals) in zip(
        BASE, filtered(root, prior, held), strict=True
    ):
        require(live[suffix] == expected, "unapproved release")
        rep = actual["checks"][BASE[suffix]]["review"]
        require(all(rep[k] == v for k, v in totals.items()), "wrong printed counts")
        for fmt in FORMATS:
            require(
                rep["measurements"][fmt][0]
                == raw["checks"][BASE[suffix]]["review"]["measurements"][fmt][0],
                "changed controls",
            )
    save(
        target,
        {"verified": True, "held": record["held"], "selection": raw, "release": actual},
    )
    print("verified all 3 weights, both formats and 3 raster grids")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    (verify if args.verify else prepare)(args.root)
