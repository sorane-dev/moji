"""Match known unambiguous targets using complete scalar or IVS sequences.

An entry in the audit is the representative sequence of a glyph, not an
exhaustive alias list. Check aliases in both cmaps, including format 14.
Retain the published glyph when sequences disagree or variants collapse.
"""

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

from fontTools.ttLib import TTFont
from pan_plan import GROUPS, digest, reach, read, store
from pan_teacher import SANS_BASE, variable


def noto(root):
    path = root / "originals/noto-sans-cjk-jp/NotoSansCJKjp-Regular.otf"
    if digest(path) != SANS_BASE:
        raise ValueError("unknown Noto Sans source")
    return path


def audit(root, cmap):
    selected = {}
    table = root / "audit-gothic/results.tsv"
    with table.open(encoding="utf-8") as stream:
        for r in csv.DictReader(stream, delimiter="\t"):
            seq = tuple(int(u[2:], 16) for u in r["cp"].split("_"))
            gid = int(r["gid"])
            if (
                r["source"] != "NotoSansCJKjp"
                or r["ref_name"] != f"gid{gid}"
                or cmap.get(seq) != gid
                or seq in selected
            ):
                raise ValueError("invalid reference match")
            selected[seq] = gid
    if len(set(selected.values())) != len(selected):
        raise ValueError("non-unique audit")
    return selected


def choose(entries, cmap, reviewed):
    accepted = []
    conflict = []
    alternative = defaultdict(list)
    for row in entries:
        if not row["codes"]:
            continue
        keys = list(map(tuple, row["codes"]))
        hits = {cmap[q] for q in keys if q in cmap}
        primary = {reviewed[q] for q in keys if q in reviewed}
        if len(hits) > 1:
            conflict.append(dict(gid=row["gid"], matches=sorted(hits), audit=len(primary)))
            continue
        if not hits:
            continue
        (gid,) = hits
        item = dict(gid=row["gid"], ref=gid, id=f"gid{gid}", audit=bool(primary))
        if primary:
            accepted.append(item)
        else:
            alternative[gid].append(item)
    return accepted, alternative, conflict


def prepare(root):
    pan = root / "pan"
    path = noto(root)
    with TTFont(path, lazy=True) as f, TTFont(variable(root, "Gothic"), lazy=True) as vf:
        cmap = reach(f)
        if reach(vf) != cmap:
            raise ValueError("Noto editions disagree")
    validated = audit(root, cmap)
    book = {}
    conflicts = {}
    plans = {}
    for group in GROUPS:
        plan = pan / f"plan-{group}.json"
        selected, extra, conflict = choose(read(plan)["rows"], cmap, validated)
        if len({x["ref"] for x in selected}) != len(selected):
            raise ValueError("collapsed glyphs")
        plans[group] = digest(plan)
        book[group] = selected
        conflicts[group] = conflict
        print(
            group, "observed", len(selected), "ambiguous", Counter(r["audit"] for r in conflict), flush=True
        )
    if len({x["ref"] for group in GROUPS for x in book[group]}) != sum(
        len(book[group]) for group in GROUPS
    ):
        raise ValueError("duplicate Noto selection")
    book["info"] = dict(
        source=digest(path),
        plans=plans,
        audit=digest(root / "audit-gothic/results.tsv"),
        conflicts=conflicts,
    )
    store(pan / "gothic-targets.json", book)
    # Noto Serif is a potential extra camera source for the otherwise
    # uncovered EX face. Keep this optional and separate from MJ.
    src = variable(root, "Mincho")
    with TTFont(src, lazy=True) as f:
        serif = reach(f)
    rows = read(pan / "plan-EX.json")["rows"]
    counter = Counter(
        serif[tuple(q)]
        for g in GROUPS
        for r in read(pan / f"plan-{g}.json")["rows"]
        for q in r["codes"]
        if tuple(q) in serif
    )
    result = []
    for r in rows:
        matches = [serif[tuple(q)] for q in r["codes"] if tuple(q) in serif]
        if (
            matches
            and len(set(matches)) == 1
            and len(matches) == counter[matches[0]]
            and all(
                0x3400 <= q[0] <= 0x9FFF or 0xF900 <= q[0] <= 0xFAFF or 0x20000 <= q[0] <= 0x323AF
                for q in r["codes"]
            )
        ):
            result.append(dict(gid=r["gid"], ref=matches[0], id=f"gid{matches[0]}", audit=False))
    store(pan / "serif-targets.json", dict(EX=result, info=dict(source=digest(src), plans=plans)))
    print("Mincho EX candidates", len(result), flush=True)


def excluded(root, group, edits):
    if "distinct" not in edits:
        return set()
    if group != "MJ":
        raise ValueError("unexpected variant overlay")
    folder = root / "pan/Gothic/MJ"
    stamp = read(folder / "distinct/verified.json")
    if (
        stamp["source"] != digest(folder / "distinct/index.json")
        or stamp["plan"] != digest(folder / "variant-camera/plan.json")
        or stamp["reverted"] != read(folder / "variant-camera/plan.json")["reverted"]
    ):
        raise ValueError("unverified Gothic variants")
    return set(stamp["reverted"])


def targets(root, group, edits=()):
    data = read(root / "pan/gothic-targets.json")
    plan = root / f"pan/plan-{group}.json"
    if data["info"]["source"] != SANS_BASE or data["info"]["plans"][group] != digest(plan):
        raise ValueError("unknown pairing")
    avoid = excluded(root, group, edits)
    return {row["gid"]: row["ref"] for row in data[group] if row["gid"] not in avoid}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    prepare(p.parse_args().root)
