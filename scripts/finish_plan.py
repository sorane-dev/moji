#!/usr/bin/env python3
"""Select opt-in terminal proposals and recheck the resulting mixed family.

Use quality-audit --by-glyph on the original and trial at the SAME weight.
Each --print takes two matching readbacks; in --verify mode add the final
directory as a third argument. See docs/terminal-review.md for examples.
"""

import argparse
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, sort_keys=True, ensure_ascii=False, indent=1) + "\n"
    )


def overlaps(a, b):
    """Half-open boxes of the same warning type must share at least half of each."""
    if a["kind"] != b["kind"]:
        return False
    x, y, r, s = a["rect"]
    u, v, p, q = b["rect"]
    common = max(0, min(r, p) - max(x, u)) * max(0, min(s, q) - max(y, v))
    return common > 0 and 2 * common >= max((r - x) * (s - y), (p - u) * (q - v))


def covered(before, after):
    """Require an injective matching. Greedy pairing can lose a valid match."""
    if len(after) > len(before):
        return False
    matches = {}

    def augment(j, seen):
        for i, old in enumerate(before):
            if i in seen or not overlaps(old, after[j]):
                continue
            seen.add(i)
            if i not in matches or augment(matches[i], seen):
                matches[i] = j
                return True
        return False

    return all(augment(j, set()) for j in range(len(after)))


def flags(old, new, strict):
    """One veto per kind per glyph. Never use a weighted sum to pay for damage."""
    if not (new["valid"] and old["valid"]):
        return {"invalid"}
    reasons = set()
    for kind in ("missing_marks", "opened_counters", "new_counters"):
        if new["topo"][kind] > old["topo"][kind]:
            reasons.add(kind)
    if not covered(old["regions"], new["regions"]):
        reasons.add("location")
    if abs(new["topo"]["cc_diff"]) > abs(old["topo"]["cc_diff"]):
        reasons.add("components")
    for k, a, b in zip(
        ("declared", "proximity"), old["junctions"], new["junctions"], strict=True
    ):
        if b > a:
            reasons.add(k)

    def sites(row):
        return Counter(
            (tuple(x["start"]), tuple(x["end"]), x["declared"])
            for x in row["gap_sites"]
        )

    if new["gap_sites"] and sites(new) - sites(old):
        reasons.add("gap_location")
    ref, big, small = old["counters"]
    if abs(new["counters"][1] - ref) > abs(big - ref):
        reasons.add("white128")
    # Do not reward a spurious opening or infer a size-specific count at
    # 24px from a 128px reference. Preserve surviving small openings too.
    after = new["counters"][2]
    if after < small or abs(after - old["ref24"]) > abs(small - old["ref24"]):
        reasons.add("white24")
    for px, a, b, bound in zip(
        (128, 48, 24, 16),
        old["iou"],
        new["iou"],
        (0.01, 0.015, 0.025, 0.035),
        strict=True,
    ):
        require(math.isfinite(a) and math.isfinite(b), "non-finite IoU")
        if b < a - (0.0 if strict else bound):
            reasons.add("iou" + str(px))
    return reasons


def pairs(folder):
    rows = {}
    with (folder / "ivs_audit.tsv").open() as f:
        for row in csv.DictReader(f, delimiter="\t"):
            key = tuple(
                row[k]
                for k in (
                    "base",
                    "var_a",
                    "gid_a",
                    "kage_a",
                    "var_b",
                    "gid_b",
                    "kage_b",
                )
            )
            require(key not in rows, f"duplicate pair {key}")
            rows[key] = row
    return rows


def glyphs(folder):
    with (folder / "quality_glyphs.jsonl").open() as f:
        yield from map(json.loads, f)


def identity(r):
    return tuple(
        r[k]
        for k in ("source", "gid", "name", "kind", "cp", "strokes", "block", "valid")
    ) + (r["counters"][0], r["ref24"], tuple(r["gothic_junctions"]))


def metrics(row):
    return [
        *row["iou"],
        sum(row["junctions"]),
        bool(row["regions"]),
        abs(row["topo"]["cc_diff"]),
        row["counters"][2],
        abs(row["ref24"] - row["counters"][2]),
    ]


def examine(dirs, strict, declined, groups, allow, names, settings):
    info = [read(d / "quality_drawing.json") for d in dirs]
    for config in info:
        for field in (
            "references",
            "part_profile",
            "glyph_count",
            "mincho_params",
            "gothic_params",
        ):
            require(config[field] == settings[field], f"different {field} in {dirs}")
    counts = Counter()
    running = [[0.0] * 9 for _ in dirs]
    valid = 0
    seen = set()
    for series in zip(*(glyphs(d) for d in dirs), strict=True):
        a, b = series[:2]
        name = a["name"]
        require(name not in seen, f"duplicate {name}")
        seen.add(name)
        require(
            all(identity(row) == identity(a) for row in series[1:]),
            f"target mismatch near {name}",
        )
        if a["valid"]:
            valid += 1
            for totals, row in zip(running, series, strict=True):
                for i, value in enumerate(metrics(row)):
                    totals[i] += value
        extra = flags(a, b, strict)
        if extra:
            declined[name].update(extra)
            counts.update(extra)
        if allow is not None:
            # This also detects unexpected changes in unselected glyphs.
            require(
                series[2] == (b if name in allow else a),
                f"unexpected output for {name} in {dirs[-1]}",
            )
    require(len(seen) == settings["glyph_count"] and valid > 0, "incomplete audit")
    if names:
        require(seen == names, "different targets")
    names.update(seen)
    tables = [pairs(d) for d in dirs]
    require(
        all(t.keys() == tables[0].keys() for t in tables[1:]), "different IVS pairs"
    )
    keys = ("mincho_confused", "mincho_collapsed")
    for key, a in tables[0].items():
        b = tables[1][key]
        group = groups[key[0]]
        group.update((key[3], key[6]))
        for k in keys:
            require({a[k], b[k]} <= {"true", "false"}, "invalid IVS flag")
            if b[k] == "true" and a[k] == "false":
                declined[key[3]].add(k)
                declined[key[6]].add(k)
                counts[k] += 1
        if allow is not None:
            expected = b if key[3] in allow or key[6] in allow else a
            require(
                tables[2][key] == expected, f"unexpected IVS result {key} in {dirs[-1]}"
            )
    summaries = []
    for data, sums, table in zip(info, running, tables, strict=True):
        summaries.append(
            dict(
                compiled=data.get("compiled"),
                valid=valid,
                iou=[x / valid for x in sums[:4]],
                junctions=int(sums[4]),
                with_regions=int(sums[5]),
                component_error=int(sums[6]),
                open24=int(sums[7]),
                counter_error24=int(sums[8]),
                pairs=len(table),
                **{k: sum(row[k] == "true" for row in table.values()) for k in keys},
            )
        )
    return {"warnings": counts, "measurements": summaries}


def close_groups(declined, groups):
    """Select a connected IVS family together (a glyph may serve two bases)."""
    dirty = True
    while dirty:
        dirty = False
        for members in groups.values():
            if any(name in declined for name in members):
                for name in members:
                    if name not in declined:
                        declined[name].add("ivs_family")
                        dirty = True


def select(opt):
    settings = read(opt.control / "quality_drawing.json")
    target = read(opt.trial / "quality_drawing.json")
    optical = target["optical"]
    require(
        not target.get("finish_plan") and not settings.get("finish_plan"),
        "need unfiltered drawing audits",
    )
    require(
        optical
        and optical["finish"] != "Original"
        and {**optical, "finish": "Original"} == settings["optical"],
        "pen comparison must keep the same base weight and response",
    )
    final = opt.verify
    dirs = [opt.control, opt.trial]
    allow = None
    if final is not None:
        allow = read(opt.plan)["allow"]
        dirs.append(final)
        checked = read(final / "quality_drawing.json")
        applied = checked.get("finish_plan")
        require(
            checked["optical"] == optical
            and applied
            and applied["stale"] == 0
            and applied["sha256"] == hashlib.sha256(opt.plan.read_bytes()).hexdigest(),
            "wrong or stale finish plan",
        )
    declined = defaultdict(set)
    groups = defaultdict(set)
    names = set()
    reports = []
    for index, stack in enumerate([dirs, *opt.printed]):
        require(len(stack) == len(dirs), "wrong number of --print directories")
        if index:
            require(
                all(
                    read(folder / "quality_drawing.json").get("compiled")
                    for folder in stack
                ),
                "expected compiled audits",
            )
        reports.append(
            examine(stack, opt.strict, declined, groups, allow, names, settings)
        )

    stamps = [read(d / "quality_stamps.json") for d in dirs]
    before, trial = stamps[:2]
    require(all(d.keys() == before.keys() for d in stamps[1:]), "different stroke sets")
    changed = set()
    for name in names:
        old = before.get(name)
        new = trial.get(name)
        if not old or not new:
            require(
                "invalid" in declined.get(name, ()), f"absent or ambiguous input {name}"
            )
            continue
        require(
            old["input"] == new["input"] and not old["changed"],
            f"different input at {name}",
        )
        require(
            old["status"] == new["status"] == "unfiltered",
            f"unexpected policy for {name}",
        )
        if new["changed"]:
            changed.add(name)
        if allow is not None:
            require(
                stamps[2][name]
                == {**new, "status": "applied" if name in allow else "held"},
                f"wrong proof stamp at {name}",
            )

    for file in opt.hold:
        extra = read(file)
        if "files" in extra:
            # FreeType examines control TTF/OTF, then trial TTF/OTF. Bind the
            # vetoes to the actual volumes, including when verifying a mix.
            require(
                len(opt.printed) == 2
                and extra["files"]
                == [
                    read(stack[i] / "quality_drawing.json")["compiled"]["gj"]
                    for i in (0, 1)
                    for stack in opt.printed
                ],
                "veto set from different compiled fonts or --print order",
            )
        for name in extra["names"]:
            require(name in names, f"unknown veto {name}")
            declined[name].add("external")
        for base in extra.get("bases", []):
            require(base in groups, f"unknown variation base {base}")
            for name in groups[base]:
                declined[name].add("external_pair")
    require(
        all(roots <= names for roots in groups.values()),
        "IVS member missing from audit",
    )
    close_groups(declined, groups)
    # A name with no change normally needs no entry. In an IVS group keep
    # all members on the same rendering path to permit verbatim verification.
    proposed = changed.copy()
    for roots in groups.values():
        proposed.update(roots)
    accepted = proposed - declined.keys()
    result = {
        "format": 1,
        "optical": optical,
        "allow": {k: trial[k]["proposal"] for k in accepted},
    }
    require(changed, "no pen changes to select")
    if final is not None:
        require(
            result == read(opt.plan),
            "selection has changed; rerun both the plan and the audits",
        )
    else:
        save(opt.plan, result)
    counts = {
        "glyphs": len(names),
        "candidates": len(changed),
        "accepted": len(changed & accepted),
        "excluded": len(changed - accepted),
        "allow": len(accepted),
        "families": len(groups),
    }
    report = dict(
        optical=optical,
        strict=opt.strict,
        verified=final is not None,
        sha256=hashlib.sha256(opt.plan.read_bytes()).hexdigest(),
        **counts,
        reasons=Counter(k for values in declined.values() for k in values),
        audits=reports,
        declined={k: sorted(v) for k, v in declined.items()},
    )
    if opt.report:
        save(opt.report, report)
    print(opt.plan.name, "checked" if final else "selected", counts, report["reasons"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "trial", "plan"):
        p.add_argument(name, type=Path)
    p.add_argument(
        "--print", dest="printed", type=Path, nargs="+", action="append", default=[]
    )
    p.add_argument("--report", type=Path)
    p.add_argument(
        "--verify",
        type=Path,
        help="read back the actual mixed audit and compare each row",
    )
    p.add_argument(
        "--hold",
        type=Path,
        action="append",
        default=[],
        help="additional JSON veto list with 'names' and optional 'bases'",
    )
    p.add_argument(
        "--strict",
        action="store_true",
        help="reject even a small IoU loss at any measured size",
    )
    select(p.parse_args())


if __name__ == "__main__":
    main()
