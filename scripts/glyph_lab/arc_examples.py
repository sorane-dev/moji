"""Choose reproducible specimens from full-population comparisons.

Never replace the user's selected weight or size with a nearby one.
Only show a ranked sample for an exact setting in the audit.
"""

from pathlib import Path

import arc_gj
import arc_holdout
import arc_screen_report as screen
import numpy as np
from arc_build import COUNTS, GROUPS
from arc_review import SIZES, WEIGHTS
from compact_choose import measurements
from fit_roster import require
from fontTools.ttLib import TTFont
from pan_plan import digest, reach, store


def labels(font):
    seen = set()
    result = {}
    for index, g in enumerate(GROUPS):
        with TTFont(font, lazy=True, fontNumber=index) as f:
            seqs = reach(f)
        names = {}
        for sequence, gid in sorted(seqs.items(), key=lambda r: (len(r[0]), r[0])):
            if sequence in seen or not gid or chr(sequence[0]).isspace():
                continue
            seen.add(sequence)
            names.setdefault(gid, sequence)
        result[g] = names
    return result


def candidates(names, items, highest=False, count=8):
    ids = np.array(list(names), dtype=int)
    values = items[ids].astype(int)
    indices = np.lexsort((ids, -values if highest else values))
    return [[int(ids[i]), list(names[ids[i]]), int(values[i])] for i in indices[:count]]


def changes(table, names, index):
    n = COUNTS[index]
    view = table.reshape(len(WEIGHTS), 1 + len(screen.MODES) * len(screen.SIZES), n)
    stats = {}
    for j, px in enumerate(screen.SIZES):
        start = 1 + j * len(screen.MODES)
        for k, mode in enumerate(screen.MODES):
            if mode not in ("normal", "light"):
                continue
            for t, w in enumerate(WEIGHTS):
                delta = view[t, start + k]["spaces"].astype(int) - view[t, start]["spaces"]
                add = candidates(names, delta, True, 4)
                remove = candidates(names, delta, False, 4)
                stats[f"{mode}-{px}-{w}"] = [r for r in add if r[2] > 0] + [r for r in remove if r[2] < 0]
    return stats


def report(folder: Path, style):
    font = folder / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
    qa = folder / "qa"
    mapping = labels(font)
    result = dict(sha256=digest(font), denominator=65534, groups={}, tables={})
    for i, g in enumerate(GROUPS):
        names = mapping[g]
        raw = np.fromfile(qa / f"{g}-screen.bin", screen.RECORD)
        samples = changes(raw, names, i)
        header = ["gid"]
        columns = [np.arange(COUNTS[i])]
        for extra, sizes, weights in [
            ("", SIZES, WEIGHTS),
            ("fractional-", arc_holdout.SIZES, arc_holdout.WEIGHTS),
        ]:
            for px in sizes:
                values = measurements(qa / f"{g}-{extra}{px}.bin", weights)
                require(len(values[0]) == COUNTS[i], "incomplete proof rows")
                for w, row in zip(weights, values, strict=True):
                    score = row["iou"][:, 0]
                    columns.append(score)
                    header.append(f"px{px}-w{w}")
                    if not extra:
                        samples[f"old-{px}-{w}"] = candidates(names, score)
        if g == "GJ":
            roster = arc_gj.priority(font)
            subset = {gid: names[gid] for gid, (_, shown) in roster.items() if shown}
            require(len(names) == 9420 and len(subset) == 2706, "GJ fit-gap coverage")
            selected = changes(raw, subset, i)
            for px in SIZES:
                weights = arc_gj.AXIS if px in arc_gj.SIZES else WEIGHTS
                label = "axis-" if px in arc_gj.SIZES else ""
                values = measurements(qa / f"GJ-{label}{px}.bin", weights)
                for w, row in zip(weights, values, strict=True):
                    key = f"old-{px}-{w}"
                    score = row["iou"][:, 0]
                    selected[key] = candidates(subset, score)
                    if key not in samples:
                        samples[key] = candidates(names, score)
            result["groups"]["GJ2706"] = selected
        path = qa / f"{g}-overlap.tsv"
        np.savetxt(
            path, np.column_stack(columns), delimiter="\t", fmt="%d", header="\t".join(header), comments=""
        )
        result["groups"][g] = samples
        result["tables"][g] = dict(rows=COUNTS[i], sha256=digest(path))
    store(qa / "examples.json", result)
