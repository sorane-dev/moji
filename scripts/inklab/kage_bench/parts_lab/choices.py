"""Count actual rendered alternatives and the mistakes they could repair.

Grades the frozen reader. Ground truth never enters candidate generation.
An upper bound on rescues from a menu is not a measured human correction
rate. Replaying the same program in two styles checks printability, not
whether a class is right.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from sources import hash_of

from .transfer import check, symbol
from .triage import GROUPS, expected

SIDE = 128


def symbols(trial):
    return tuple(symbol(p["name"]) for p in trial["draft"]["parts"])


def inputs(folder, group):
    root = folder / group
    data = np.memmap(root / "all.bin", dtype="u1", mode="r")
    check(len(data) % (SIDE * SIDE * 10) == 0, "short pair file")
    data = data.reshape(-1, 5, 2, SIDE, SIDE)
    with (root / "stable.jsonl").open() as before, (root / "all.jsonl").open() as new:
        for label, original, row, ink in zip(
            expected(group),
            map(json.loads, before),
            map(json.loads, new),
            data,
            strict=True,
        ):
            code, axis, part = label
            options = row.pop("alternatives", None)
            check(row == original and row["omit"] == code, "reader changed")
            if not row.get("trials"):
                check(not options and not ink.any(), "spurious alternatives")
                yield code, None
                continue
            first = row["trials"][0]
            keys = symbols(first)
            truth = tuple(map(symbol, part))
            check(None not in keys + truth and len(options) == 2, "unknown parts")
            candidates = [first, None, None, None, None]
            roots = [None] * 5
            check(len(row["inspection"]["priority"]) == 2, "missing inspection")
            for j, items in enumerate(options):
                check(len(items) <= 2, "extra trials")
                distinct = {keys[j]}
                for r, item in enumerate(items):
                    ai = 1 + 2 * j + r
                    trial = item["trial"]
                    signs = symbols(trial)
                    check(
                        keys[1 - j] == signs[1 - j]
                        and signs[j] not in distinct
                        and signs[j] is not None,
                        "wrong side or duplicate",
                    )
                    distinct.add(signs[j])
                    candidates[ai] = trial
                    roots[ai] = item["review"]
            valid = ink.reshape(5, 2, -1).any(2)
            for k, t in enumerate(candidates):
                check(
                    bool(valid[k, 0]) == bool(valid[k, 1]) == (t is not None),
                    f"missing trial pixels at {code} {k}",
                )
            right = np.array(
                [
                    t is not None and row["axis"] == axis and symbols(t) == truth
                    for t in candidates
                ]
            )
            exact = np.array(
                [
                    t is not None
                    and row["axis"] == axis
                    and [p["name"] for p in t["draft"]["parts"]] == list(part)
                    for t in candidates
                ]
            )
            flagged = row["inspection"]["check"]
            visible = (
                np.array([True] + [x for x in flagged for _ in range(2)]) & valid[:, 0]
            )
            side = int(np.argmax(row["inspection"]["priority"]))
            single = visible & np.array([True] + [i == side for i in (0, 0, 1, 1)])
            yield (
                code,
                {
                    "raw": row,
                    "axis": axis,
                    "target": part,
                    "ok": right,
                    "exact": exact,
                    "visible": visible,
                    "one": single,
                    "present": valid[:, 0],
                    "bitmaps": ink,
                    "trials": candidates,
                    "reviews": roots,
                },
            )


def oracle(t, show, truth, slot):
    if truth[0]:
        return
    candidates = truth & show
    if not candidates.any():
        return
    choices = np.flatnonzero(candidates)
    j = int(choices[0])
    slot["repairable"] += 1
    slot["first" if j % 2 == 1 else "second"] += 1
    if (t["exact"] & show).any():
        slot["exact"] += 1

    def admissible(k):
        return not any(m["outside"] or m["hidden"] for m in t["reviews"][k])

    slot["insideBothParts"] += int(any(admissible(k) for k in choices))
    slot["lessOverlap"] += int(
        t["trials"][j]["fitted"]["iou"] < t["trials"][0]["fitted"]["iou"]
    )


def count(folder, group):
    summary = Counter()
    totals = {k: Counter() for k in ("one", "visible", "present")}
    greedy = {k: Counter() for k in ("iou", "likeness")}
    identities = {}
    for u, t in inputs(folder, group):
        summary["total"] += 1
        if t is None:
            summary["noDraft"] += 1
            continue
        ok = t["ok"]
        summary["correct"] += int(ok[0])
        summary["wrong"] += int(not ok[0])
        summary["firstExact"] += int(t["exact"][0])
        if any(t["raw"]["inspection"]["check"]):
            summary["flagged"] += 1
            summary["flaggedWrong"] += int(not ok[0])
        for k, a in totals.items():
            show = t[k]
            a["trials"] += int(show.sum() - 1)
            a["rows"] += int(show[1:].any())
            oracle(t, show, ok, a)
        for k, c in greedy.items():
            shown = np.flatnonzero(t["visible"])
            best = max(shown, key=lambda j: t["trials"][j]["fitted"][k])
            c["changed"] += int(best != 0)
            c["gained"] += int(not ok[0] and ok[best])
            c["lost"] += int(ok[0] and not ok[best])
            c["correct"] += int(ok[best])
        if u in map(ord, "搗排嵐恫"):
            identities[chr(u)] = [
                {
                    "kage": t["trials"][k]["kage"],
                    "correct": bool(ok[k]),
                    "iou": t["trials"][k]["fitted"]["iou"],
                }
                for k in np.flatnonzero(t["visible"])
            ]
    print(
        group, dict(summary), dict(totals["visible"]), dict(greedy["iou"]), flush=True
    )
    return {
        "source": {
            k: hash_of(folder / group / k)
            for k in ("stable.jsonl", "all.jsonl", "all.bin")
        },
        "summary": summary,
        "menu": totals,
        "greedy": greedy,
        "examples": identities,
    }


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("folder", type=Path)
    a.add_argument("group", choices=GROUPS)
    args = a.parse_args()
    result = count(args.folder, args.group)
    (args.folder / args.group / "choices.json").write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )
