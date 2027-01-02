"""Split a reproducible GJ proof and merge decisions relative to its initial sheet."""

from __future__ import annotations

import csv
from pathlib import Path

from noto_parts import check, sha

from . import gj_archive, gj_match, records


def assignments(rows, groups):
    """Contiguous ranges of GJ numbers, balanced by the number of proposals."""
    ids = sorted(k for k, r in rows.items() if "signature" in r and "recipe" in r)
    check(1 <= groups <= len(ids), "Expected 1 to one group per GJ proposal")
    size, extra = divmod(len(ids), groups)
    result = {}
    pos = 0
    for i in range(groups):
        end = pos + size + int(i < extra)
        result[f"part-{i + 1:02d}"] = ids[pos:end]
        pos = end
    return result


def distribute(folder, rows, seats):
    directory = folder / "assignments"
    directory.mkdir()
    for name, keys in seats.items():
        records.table(
            directory / (name + ".tsv"),
            gj_archive.FIELDS[:3],
            ((k, rows[k]["seq"], rows[k]["signature"]) for k in keys),
        )


def validate(folder, rows, proof, base):
    info = records.report(folder, "gj-review")
    check(
        info["proof"] == sha(proof / "summary.json")
        and info["decision_sheet"] == sha(base),
        "Review and initial decisions must come from this proof",
    )
    seats = assignments(rows, info["groups"])
    for name, keys in seats.items():
        path = Path("assignments") / (name + ".tsv")
        check(path.as_posix() in info["files"], "Missing assignment " + name)
        with (folder / path).open(encoding="utf8", newline="") as f:
            check(
                list(csv.reader(f, delimiter="\t"))
                == [list(gj_archive.FIELDS[:3])]
                + [[k, rows[k]["seq"], rows[k]["signature"]] for k in keys],
                "Changed assignment " + name,
            )
    return {
        k + "-" + info["decision_sheet"][:12] + ".tsv": set(ks)
        for k, ks in seats.items()
    }


def combine(rows, base, paths, scope=None):
    """Unchanged rows are context. Incompatible edits require a new human choice."""
    edits = {}
    conflicts = set()
    for path in paths:
        received = gj_archive.decisions(path, rows)
        if scope is not None:
            allowed = scope.get(path.name)
            check(allowed, "Unknown assignment or revision: " + path.name)
            check(
                base.keys() & allowed <= received.keys() <= allowed,
                "Missing initial or out-of-scope decisions: " + path.name,
            )
        for k, d in received.items():
            memo = d["memo"]
            check(
                not any(ch in memo for ch in "\t\r\n")
                and len(memo.encode("utf-16-le")) <= 2000,
                "Invalid review memo: " + k,
            )
            if base.get(k) == d:
                continue
            if k in edits and d != edits[k]:
                conflicts.add(k)
            edits[k] = d
    check(not conflicts, "Conflicting GJ decisions: " + ", ".join(sorted(conflicts)))
    return base | edits, len(edits)


def run(args):
    entries = gj_match.registry(args.reference)
    rows = gj_archive.read(args.proof, entries)
    check(rows.keys() == entries.keys(), "Expected a full set of GJ figures")
    base = gj_archive.decisions(args.base, rows)
    scope = (
        validate(args.assignments, rows, args.proof, args.base)
        if args.assignments
        else None
    )
    merged, count = combine(rows, base, args.sheets, scope)
    with records.destination(args.dest, "gj-merge") as (out, meta):
        dest = out / "gj-merged.tsv"
        records.table(
            dest,
            gj_archive.FIELDS,
            ([merged[k][f] for f in gj_archive.FIELDS] for k in sorted(merged)),
        )
        check(
            gj_archive.decisions(dest, rows) == merged,
            "Could not replay merged decisions",
        )
        meta.update(
            total=len(merged),
            changed=count,
            proof=sha(args.proof / "summary.json"),
            base=sha(args.base),
            sheets=sorted(sha(f) for f in args.sheets),
            assignments=sha(args.assignments / "summary.json") if scope else None,
        )
    print("GJ decisions", len(merged), "changed", count, args.dest / dest.name)
