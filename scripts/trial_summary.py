#!/usr/bin/env python3
"""Account for the intended repair AND every side effect of each one-stroke trial.

This is a table of observations, never an approval list. In particular an
event at one ppem in one rasterizer is grounds for inspection, not a finding
that the KAGE, the hinting program or the reference glyph is wrong.
"""

import argparse
from collections import Counter
from pathlib import Path

import freetype as ft
from check_weight_order import draw
from finish_plan import read, require, save
from trial_catalog import CAT, FACES, HANDS, PATCHES, hashfile
from trial_prints import (
    COVER,
    READS,
    SIZES,
    check_input,
    normal,
    open_volumes,
    stable_intersection,
)

DRIVERS = ("ttf", "otf", "grid", "plain", "default")
STEPS = (24, 192, 512)
FAMILY = ("light", "regular", "medium")


def settings(evidence, edits):
    require(
        evidence["review_only"] is True
        and evidence["edits"] == hashfile(edits)
        and list(evidence["faces"]) == list(FACES)
        and list(evidence["hands"]) == list(HANDS)
        and list(evidence["sizes"]) == list(SIZES)
        and list(evidence["levels"]) == list(COVER)
        and evidence["grids"] == [list(pair) for pair in READS]
        and list(evidence["freetype"]) == list(ft.version()),
        "need the complete proof",
    )


def evidence_by_hand(case, hand, proofs):
    """Match exactly the same line or the same overlapping site in all prints."""
    joins = []
    removed = []
    warnings = []
    changes = []
    modes = {}
    for label, record in proofs.items():
        form = hand + ("/ttf" if FACES[label][0] == "ttf" else "/cff")
        require(record["form"] == form, "unexpected face")
        warnings.extend([[label, *p] for p in record["warnings"]])
        segments = case["bridges"].get(form, [])
        require(
            [r["grid"] for r in record["large"]] == [list(pair) for pair in READS],
            "missing size",
        )
        for row in record["large"]:
            joins.append(
                {(*segments[j]["start"], *segments[j]["end"]) for j in row["joined"]}
            )
            removed.append([normal(w, row["grid"][0]) for w in row["removed"]])
        require(
            set(record["small"]) == ({label, "default"} if label == "ttf" else {label}),
            "missing driver",
        )
        for mode, sizes in record["small"].items():
            require([r["size"] for r in sizes] == list(SIZES), "missing small size")
            modes[mode] = [r["size"] for r in sizes if r["different"]]
            for row in sizes:
                counts = Counter()
                keys = set()
                for level, kind, index, change in row["changes"]:
                    require(
                        level in COVER
                        and kind in ("ink", "white")
                        and change in ("lost", "gained")
                        and type(index) is int
                        and index > 0
                        and (level, kind, index) not in keys,
                        "invalid identity",
                    )
                    keys.add((level, kind, index))
                    counts[kind, change] += 1
                    changes.append([mode, row["size"], level, kind, index, change])
                for kind in ("ink", "white"):
                    require(
                        all(
                            counts[kind, d] == row[kind][d] for d in ("lost", "gained")
                        ),
                        "bad event count",
                    )
    require(set(modes) == set(DRIVERS), "incomplete small proof")
    sites = stable_intersection(removed)
    across = sorted(set.intersection(*joins))
    found = {r["kind"] for r in sites}
    if across:
        found.add("junction")
    need = {kind for face, kind in case["stable"] if face == hand}
    return {
        "expected": sorted(need),
        "missing": sorted(need - found),
        "regions": [{"kind": z["kind"], "rect": z["rect"]} for z in sites],
        "bridges": across,
        "warnings": warnings,
        "changedPixelsAt": modes,
        "events": changes,
    }


def weight_order(paths, records):
    """An unaffected glyph has already had its metrics and program compared."""
    values = {}
    for label in FACES:
        trial = {}
        for tag in (0, *records):
            faces = [
                ft.Face(str(paths[weight + "/" + label][tag])) for weight in FAMILY
            ]
            for size in STEPS:
                for face in faces:
                    face.set_pixel_sizes(0, size)
                relevant = records.values() if tag == 0 else (records[tag],)
                for relevant_set in relevant:
                    for code, case in relevant_set.items():
                        gids = [face.get_char_index(code) for face in faces]
                        require(
                            gids[0] and len(set(gids)) == 1, "different family mapping"
                        )
                        amounts = [
                            draw(face, index)
                            for face, index in zip(faces, gids, strict=True)
                        ]
                        require(all(amounts), "empty glyph")
                        key = case["change"]["id"]
                        out = trial.setdefault(key, {"before": [], "after": []})
                        out["after" if tag else "before"].append(amounts)
        for key, item in trial.items():
            for series in item.values():
                require(len(series) == len(STEPS), "incomplete weights")
            values.setdefault(key, {})[label] = item
    return values


def judge(hands, weights):
    missing = sum(len(r["missing"]) for r in hands.values())
    added = sum(len(r["warnings"]) for r in hands.values())
    flips = {
        stage: [
            [label, step]
            for label, t in weights.items()
            for step, (lo, mid, hi) in zip(STEPS, t[stage], strict=True)
            if not lo < mid < hi
        ]
        for stage in ("before", "after")
    }
    events = Counter()
    for table in hands.values():
        for mode, size, level, kind, index, side in table["events"]:
            events[side + "_" + kind] += 1
    require(any(r["expected"] for r in hands.values()), "no target for this definition")
    return {
        "matched": not missing,
        "newWarnings": added,
        "nonIncreasing": flips,
        **{
            side + "_" + k: events[side + "_" + k]
            for k in ("ink", "white")
            for side in ("lost", "gained")
        },
    }


def summarize(root, edits, report, catalog, patches):
    data = read(report)
    settings(data, edits)
    trials = check_input(root, catalog, edits, patches)
    require(len(trials) == data["batches"], "trial count")
    cases = {case["change"]["id"]: case for case in read(edits)["cases"]}
    paths = {}
    for hand in HANDS:
        for label in FACES:
            key = hand + "/" + label
            files, hashes, common = open_volumes(
                root, [0, *trials], hand, label, data["inputs"]["acgjm"]
            )
            stamp = data["prints"][key]
            require(
                stamp["files"] == hashes and common == data["inputs"],
                "recheck the builds",
            )
            require(set(data["measurements"][key]) == set(cases), "missing changes")
            for test, group in zip(stamp["tested"], trials.values(), strict=True):
                intended = {
                    "gj" + case["change"]["figure"][2:] for case in group.values()
                }
                require(
                    intended == set(test["targets"])
                    and set(test["changed"]) <= intended,
                    "unexpected changes",
                )
            paths[key] = files
    weights = weight_order(paths, trials)
    rows = []
    for tag, trial in trials.items():
        for case in trial.values():
            uid = case["change"]["id"]
            hands = {
                hand: evidence_by_hand(
                    case,
                    hand,
                    {
                        label: data["measurements"][hand + "/" + label][uid]
                        for label in FACES
                    },
                )
                for hand in HANDS
            }
            summary = judge(hands, weights[uid])
            print(uid[:17], summary)
            rows.append(
                {
                    "id": uid,
                    "batch": tag,
                    "hands": hands,
                    "weights": weights[uid],
                    "judgement": summary,
                }
            )
    return {
        "schema": 1,
        "review_only": True,
        "report": hashfile(report),
        **{
            k: data[k]
            for k in (
                "edits",
                "inputs",
                "freetype",
                "grids",
                "sizes",
                "levels",
                "prints",
            )
        },
        "steps": STEPS,
        "eventFields": ["driver", "ppem", "level", "kind", "region", "change"],
        "cases": sorted(rows, key=lambda row: row["id"]),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("edits", "folder", "report", "output"):
        p.add_argument(field, type=Path)
    p.add_argument("--catalog", type=Path, default=CAT)
    p.add_argument("--patches", type=Path, default=PATCHES)
    a = p.parse_args()
    require(not a.output.exists(), "choose a new output path")
    save(a.output, summarize(a.folder, a.edits, a.report, a.catalog, a.patches))
