"""Audit a new release against an earlier static Mincho OFL OTC.

The two core faces preserve their original slot order. Verify this contract
before comparing shared slots, including those with no public figure number.
New slots have no predecessor. This is separate from GSUB and IVS QA.
"""

from __future__ import annotations

import csv
from collections import Counter

from fontTools.ttLib import TTFont
from noto_parts import check, sha

from ...repertoire import mapping, sequence


def slots(font):
    check(
        "glyf" in font and "fvar" not in font and font["OS/2"].usWeightClass == 400,
        "Expected a static 400 TrueType face",
    )
    data = memoryview(font.reader["glyf"])
    offsets = font["loca"].locations
    horizontal = font["hmtx"].metrics
    vertical = font["vmtx"].metrics
    for i, name in enumerate(font.getGlyphOrder()):
        raw = data[offsets[i] : offsets[i + 1]]
        check(
            not raw or not raw[0] & 128,
            "Cannot compare composite glyf data in isolation",
        )
        yield raw, horizontal[name], vertical[name]


def stable(before, after):
    check(before["head"].unitsPerEm == after["head"].unitsPerEm, "Changed em size")
    check(before["maxp"].numGlyphs <= after["maxp"].numGlyphs, "Removed core slots")
    new = mapping(after)
    for code, name in mapping(before).items():
        check(
            code in new and before.getGlyphID(name) == after.getGlyphID(new[code]),
            "Missing or reassigned baseline key " + sequence(code),
        )
    return new


def compare(old, new):
    counts = Counter()
    edits = []
    for i, (a, b) in enumerate(zip(old, new)):
        counts["compared"] += 1
        changed = [
            name
            for name, x, y in zip(("glyf", "hmtx", "vmtx"), a, b, strict=True)
            if x != y
        ]
        if changed:
            edits.append((i, "+".join(changed)))
            counts.update(changed)
    return counts, edits


def audit(before, faces, specs, entries, output, *, review_round=False):
    """Keep the last review and the last release separate.

    A review can be a subset of a release diff, or include reversions.
    Only the release comparison may flag stale entries in the main ledger.
    The review list contains figure IDs, never assumed cross-font GIDs.
    """
    old_hash = sha(before)
    new_hash = faces["om"][2]
    total = Counter()
    figures = []
    filename = "round.tsv" if review_round else "changes.tsv"
    with (output / filename).open("w", encoding="utf8", newline="") as fp:
        w = csv.writer(fp, delimiter="\t", lineterminator="\n")
        w.writerow(
            [
                "face",
                "gid",
                "figure",
                "sequence",
                "tables",
                "review",
                "before_sha256",
                "after_sha256",
            ]
        )
        for key, prefix in (("om", "MJ"), ("og", "GJ")):
            current, index, _ = faces[key]
            with (
                TTFont(before, fontNumber=index, lazy=True) as old,
                TTFont(current, fontNumber=index, lazy=True) as new,
            ):
                codes = stable(old, new)
                groups = {}
                for label, code, _, _, gid in specs:
                    if label.startswith(prefix):
                        check(
                            gid not in groups and new.getGlyphID(codes[code]) == gid,
                            "Inconsistent inventory for " + label,
                        )
                        groups[gid] = (label, sequence(code))
                counts, edits = compare(slots(old), slots(new))
                total.update(counts)
                total["added"] += new["maxp"].numGlyphs - old["maxp"].numGlyphs
                for gid, tables in edits:
                    label, spell = groups.get(gid, ("", ""))
                    if review_round and label:
                        figures.append(label)
                    action = entries.get(label, [""])[0]
                    # A stale signature, an unreviewed drawing or a change
                    # to vertical metrics alone deserves an explicit look.
                    if not action or action == "recheck" or tables == "vmtx":
                        action = "recheck"
                        if label and not review_round:
                            entries.setdefault(label, ["", "", "", ""])[0] = action
                    w.writerow(
                        [prefix, gid, label, spell, tables, action, old_hash, new_hash]
                    )
                    total["changed"] += 1
                    total["recheck"] += int(action == "recheck")
    summary = {"baseline": old_hash, "changed": total["changed"], **total}
    if review_round:
        summary["figures"] = figures
    return summary
