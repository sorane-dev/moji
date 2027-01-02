"""Create a local Regular proof from paired readings, never a distribution."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from noto_parts import HASHES, check, sha

from ..mincho import regional
from ..mincho.quickproof import scope
from ..mincho.quickproof.run import impression
from . import (
    font,
    gj_eval,
    gj_fit,
    gj_match,
    gj_parts,
    library,
    material,
    pairing,
    recipes,
    records,
)


@dataclass
class Proof:
    glyph: object


def partition(packet):
    """One isolated set of FreeType and CFF objects per worker."""
    args, items = packet
    cv2.setNumThreads(1)
    ink = ft.Face(str(args.font))
    ref = ft.Face(str(args.reference))
    names, _ = material.inventory(args.font, {})
    rows = []

    def original(gid, size=160):
        return impression(ref, gid, size)

    with TTFont(args.font, fontNumber=0, lazy=True) as face:
        bank = gj_parts.Source(face, names, lambda gid: impression(ink, gid))
        for label, entry, state, readings in items:
            r = {
                "id": label,
                "gid": entry["gid"],
                "seq": entry["sequence"],
                "state": state,
            }
            rows.append(r)
            if state != "paired":
                continue
            art, r["state"] = gj_fit.fit(bank, original, readings)
            if art:
                recipe = gj_fit.manifest(art, entry, names)
                r.update(
                    axis=art.reading.axis,
                    split=art.reading.subject.split,
                    gap=art.gap,
                    rank=art.cost,
                    whole=art.whole,
                    warnings=art.warnings,
                    scores=[p.distance for p in art.parts],
                    recipe=recipe,
                    signature=gj_eval.bind(label, entry, art.reading.axis, recipe),
                )
                # Verify the serialized contour instructions independently.
                r["_trial"] = art.glyph.compile(None)
    return rows


def select(args, entries, names):
    labels = scope.figure_list(args.selection) if args.selection else sorted(entries)
    check(set(labels) <= entries.keys(), "Expected existing GJ numbers")
    wanted = set(labels)
    cases = [
        (k, entries[k], status, choices)
        for k, status, choices in gj_match.load(args.readings, entries, names)
        if k in wanted
    ]
    check(len(cases) == len(labels), "Incomplete readings")
    if args.jobs == 1:
        return partition((args, cases))
    count = min(args.jobs, len(cases))
    with ProcessPoolExecutor(max_workers=count) as pool:
        chunks = pool.map(partition, [(args, cases[j::count]) for j in range(count)])
        return sorted([r for group in chunks for r in group], key=lambda row: row["id"])


def rebuild(out, args, entries, rows):
    images = {}
    with TTFont(args.font, fontNumber=0, lazy=True) as face:
        library.credits(face, args.font, "noto", out)
        catalog = {
            regional.CURRENT: (regional.mappings(face, args.font), face.getGlyphSet())
        }
        for r in rows:
            if r["state"] != "drawn":
                continue
            label = r["id"]
            g, gap = gj_fit.replay(entries[label], r["axis"], r["recipe"], catalog)
            check(
                gap == r["gap"] and g.compile(None) == r.pop("_trial"),
                "Changed CFF replay for " + label,
            )
            images[label] = Proof(g)
            r["proof_gid"] = len(images)
    notice = out / "NOTICE.txt"
    with notice.open("a", encoding="utf8") as stream:
        stream.write(
            "\nLocal inspection only. GJ forms compared with the Digital Agency's\n"
            "2026-08-18 additional font. Only Noto Serif CJK outlines are used.\n"
            "Temporary private-use assignments are specific to this study.\n"
            "https://www.digital.go.jp/policies/local_governments/character-specification\n"
        )
    if not images:
        return
    font.write_subset(out, out, entries, images, with_licenses=False)
    proof = ft.Face(str(out / font.PROOF))
    locations = {k: j for j, k in enumerate(images, 1)}

    def draw(k):
        gid = locations[k]
        check(
            gid == proof.get_char_index(entries[k]["inputs"][0][0]), "Changed proof GID"
        )
        mask = impression(proof, gid)
        check(np.any(mask), "Empty GJ proof " + k)
        return mask

    gj_eval.audit(entries, ft.Face(str(args.reference)), rows, draw)


def run(args):
    check(1 <= args.jobs <= 64, "Expected between 1 and 64 workers")
    entries = gj_match.registry(args.reference)
    names, _ = material.inventory(args.font, {})
    with records.destination(args.dest, "gj-compose") as (out, meta):
        rows = select(args, entries, names)
        rebuild(out, args, entries, rows)
        counts = Counter(r["state"] for r in rows)
        reasons = Counter(k for r in rows for k in r.get("warnings", ()))
        records.lines(out / "figures.jsonl", rows)
        fields = [
            "id",
            "seq",
            "gid",
            "proof_gid",
            "state",
            "axis",
            "gap",
            "whole",
            "nearest",
            "distance",
            "other",
            "alternative",
            "signature",
        ]
        records.table(
            out / "figures.tsv",
            ["figure", "sequence", "reference_gid", *fields[3:], "warnings"],
            (
                [*(r.get(k, "") for k in fields), ",".join(r.get("warnings", ()))]
                for r in rows
            ),
        )
        records.table(
            out / "parts.tsv",
            ["figure", *recipes.FIELDS],
            (
                [r["id"], *(row[k] for k in recipes.FIELDS)]
                for r in rows
                for row in r.get("recipe", ())
            ),
        )
        meta.update(
            font=HASHES["Serif"],
            reference=sha(args.reference),
            readings=sha(args.readings / "summary.json"),
            selection=sha(args.selection) if args.selection else None,
            total=len(rows),
            states=dict(counts),
            drawn=counts["candidate"] + counts["flag"],
            warnings=dict(reasons),
            full_reference=len(entries),
            algorithms={
                m.__name__: sha(Path(m.__file__))
                for m in (pairing, gj_match, gj_parts, gj_fit, gj_eval, material, font)
            }
            | {__name__: sha(Path(__file__))},
        )
    print("GJ", len(rows), dict(counts), dict(reasons))
