"""Read GJ figures by their own names, using Noto side templates.

Only the candidate splits and Noto locations cross the file boundary.
GJ names and private-use scalars are a bijection, not consecutive GIDs.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import freetype as ft
from fontTools.ttLib import TTFont
from noto_parts import HASHES, check, sha

from .. import gj_check, supplements
from ..mincho.quickproof.run import impression
from . import boundaries, material, orientation, pairing, profiles, records
from .pairing import AXES, Location, Match, Reading


def registry(path):
    check(
        sha(path) == supplements.DIGESTS[supplements.ADMIN],
        "Expected acgjm.ttf 20260818",
    )
    with TTFont(path, lazy=True) as admin:
        entries = {
            label: {
                "gid": admin.getGlyphID(label.lower()),
                "inputs": [(cp,)],
                "sequence": f"U+{cp:X}",
                "sample": gj_check.sample(label),
            }
            for cp, label in supplements.identities(admin).items()
        }
    return dict(sorted(entries.items()))


def run(args):
    entries = registry(args.reference)
    names, _ = material.inventory(args.font, {})
    source = ft.Face(str(args.font))
    sample = ft.Face(str(args.reference))
    with records.destination(args.dest, "gj-match") as (out, meta):
        readings, seen, stats = pairing.analyze(
            lambda gid: impression(source, gid),
            list(names),
            [item["gid"] for item in entries.values()],
            lambda gid: impression(sample, gid),
        )
        rows = []
        counts = {}
        for label, entry in entries.items():
            gid = entry["gid"]
            choices = readings.get(gid, [])
            state = (
                "cursive"
                if entry["sample"] != "other"
                else "paired"
                if choices
                else "distance"
                if gid in seen
                else "split"
            )
            counts[state] = counts.get(state, 0) + 1
            rows.append(
                {
                    "id": label,
                    "sequence": entry["sequence"],
                    "gid": gid,
                    "sample": entry["sample"],
                    "state": state,
                    "cuts": [asdict(row) for row in choices]
                    if state == "paired"
                    else [],
                }
            )
        records.lines(out / "readings.jsonl", rows)
        records.table(
            out / "readings.tsv",
            (
                "figure",
                "sequence",
                "reference_gid",
                "sample",
                "state",
                "order",
                "first_distance",
                "second_distance",
            ),
            (
                [
                    r["id"],
                    r["sequence"],
                    r["gid"],
                    r["sample"],
                    r["state"],
                    *(
                        [
                            r["cuts"][0]["axis"],
                            *(m[0]["cost"] for m in r["cuts"][0]["matches"]),
                        ]
                        if r["cuts"]
                        else ["", "", ""]
                    ),
                ]
                for r in rows
            ),
        )
        meta.update(
            reference=sha(args.reference),
            font=HASHES["Serif"],
            figures=len(rows),
            sources=len(names),
            counts=counts,
            split=len(seen),
            inventory=stats,
            nearest=pairing.RETRIEVE,
            limit=pairing.LIMIT,
            ppem=160,
            algorithms={
                m.__name__: sha(Path(m.__file__))
                for m in (
                    boundaries,
                    material,
                    orientation,
                    pairing,
                    profiles,
                    supplements,
                    gj_check,
                )
            }
            | {__name__: sha(Path(__file__))},
        )
    print("GJ", len(rows), counts)


def parse(row, entry, names):
    check(
        row["gid"] == entry["gid"]
        and row["sequence"] == entry["sequence"]
        and row["sample"] == entry["sample"],
        "GJ figure reassigned",
    )
    check(
        row["state"] in ("paired", "distance", "split", "cursive")
        and bool(row["cuts"]) == (row["state"] == "paired")
        and (entry["sample"] != "other") == (row["state"] == "cursive"),
        "Invalid GJ decision",
    )
    out = []
    for cut in row["cuts"]:
        axis = cut["axis"]
        loc = Location(**cut["subject"])
        check(
            axis in AXES
            and loc.gid == entry["gid"]
            and loc.split >= 0
            and len(cut["matches"]) == 2,
            "Unexpected split",
        )
        matches = tuple(
            tuple(Match(m["cost"], Location(**m["location"])) for m in side)
            for side in cut["matches"]
        )
        for group in matches:
            check(
                0 < len(group) <= pairing.RETRIEVE
                and tuple(sorted(set(group))) == group
                and all(
                    m.location.gid in names
                    and m.location.split >= 0
                    and 0 <= m.cost <= pairing.LIMIT
                    for m in group
                ),
                "Invalid Noto shortlist",
            )
        out.append(Reading(axis, loc, matches))
    return row["state"], out


def load(folder, entries, names):
    meta = records.report(folder, "gj-match")
    check(
        meta["reference"] == supplements.DIGESTS[supplements.ADMIN]
        and meta["font"] == HASHES["Serif"]
        and meta["sources"] == len(names)
        and meta["figures"] == len(entries)
        and meta["limit"] == pairing.LIMIT,
        "Unexpected GJ search",
    )
    with (folder / "readings.jsonl").open(encoding="utf8") as stream:
        for label, row in zip(entries, map(json.loads, stream), strict=True):
            check(row["id"] == label, "Missing or repeated GJ")
            yield label, *parse(row, entries[label], names)
