"""Compare the pre-trim and exported static weights, including the same IVS sets."""

import json
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

import numpy as np
from finish_plan import flags, glyphs, identity, pairs, require, save

from .sizes import ROOT


def compare(before, after):
    old = {identity(row): row for row in glyphs(before)}
    total = len(old)
    warns = Counter()
    restored = Counter()
    differences = Counter()
    affected = []
    n = 0
    iou = []
    for row in glyphs(after):
        prev = old.pop(identity(row))
        if row == prev:
            continue
        n += 1
        if row["regions"] != prev["regions"]:
            differences["region_geometry"] += 1
        if bool(row["regions"]) != bool(prev["regions"]):
            differences["warning_membership"] += 1
        for f in ("topo", "junctions", "gap_sites", "counters"):
            if prev[f] != row[f]:
                differences[f] += 1
        if not row["valid"]:
            continue
        iou.append(np.subtract(row["iou"], prev["iou"]))
        bad = flags(prev, row, False)
        good = flags(row, prev, False)
        if bad or good:
            affected.append(
                [row["source"], row["gid"], row["name"], sorted(bad), sorted(good)]
            )
        warns.update(bad)
        restored.update(good)
    require(not old, "omitted glyphs")
    u, v = pairs(before), pairs(after)
    require(u.keys() == v.keys(), "changed IVS set")
    ivs = {"pairs": len(u)}
    for key in ("mincho_collapsed", "mincho_confused"):
        a, b = ({k for k, r in q.items() if r[key] == "true"} for q in (u, v))
        ivs[key] = {
            "previous": len(a),
            "next": len(b),
            "introduced": len(b - a),
            "fixed": len(a - b),
        }
    delta = np.array(iou)
    result = {
        "targets": total,
        "ivs": ivs,
        "changes": differences,
        "changedRecords": n,
        "vetoes": warns,
        "reverseVetoes": restored,
        "examples": affected,
        "iouMinDiff": delta.min(0).tolist() if iou else [],
        "iouMaxDiff": delta.max(0).tolist() if iou else [],
    }
    print(
        json.dumps({k: v for k, v in result.items() if k != "examples"}),
        len(affected),
        flush=True,
    )
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--before", default="next-otf")
    p.add_argument("--after", default="wd-trim-otf")
    o = p.parse_args()
    audit = o.root / "audit"
    save(
        audit / o.after / "diff.json",
        {
            k: compare(audit / o.before / k, audit / o.after / k)
            for k in ("light", "medium")
        },
    )
