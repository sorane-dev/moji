"""Re-read GJ proposals after a local change, and bind review to the new curves."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import freetype as ft
from fontTools.ttLib import TTFont
from noto_parts import HASHES, check, sha

from .. import gj_check
from ..mincho import posts
from ..mincho.quickproof.run import impression
from . import (
    font,
    gj_adjust,
    gj_archive,
    gj_balance,
    gj_compose,
    gj_eval,
    gj_fit,
    gj_marks,
    gj_match,
    gj_parts,
    gj_patch,
    gj_signs,
    gj_strokes,
    pairing,
    records,
)

SIZES = (256, 384, 512)


def rescan(r, original, after):
    flags = []
    a, b = original(160), after(160)
    if gj_check.counts(a) != gj_check.counts(b):
        flags.append("topology160")
    diff = list(gj_marks.changes(a, b))
    if diff:
        flags.append("cap")
        r["unresolved"] = diff
    more = list(gj_signs.changes(a, b))
    if more:
        flags.extend(sorted({name.split("-")[0] for name, _, _ in more}))
        r.setdefault("unresolved", []).extend(more)
    for size in SIZES:
        flags.extend(f"{x}{size}" for x in gj_fit.warnings(original(size), after(size)))
    r["ink_per_mille"] = round(int(b.sum()) * 1000 / int(a.sum()))
    r["whole"] = gj_parts.tile_cost(a, b)
    if r["whole"] > pairing.LIMIT:
        flags.append("whole")
    original_parts = list(pairing.segments(a, r["axis"]))[r["split"]]
    choices = []
    for pair in pairing.segments(b, r["axis"]):
        if not gj_parts.proportions(
            r["axis"],
            list(map(pairing.box, original_parts)),
            list(map(pairing.box, pair)),
        ):
            continue
        if any(
            gj_check.counts(s) != gj_check.counts(t)
            for s, t in zip(original_parts, pair, strict=True)
        ):
            continue
        choices.append(
            tuple(
                gj_parts.tile_cost(s, t)
                for s, t in zip(original_parts, pair, strict=True)
            )
        )
    if choices:
        r["scores"] = min(choices, key=lambda v: (max(v), sum(v), v))
    else:
        flags.append("split")
    r["warnings"] = flags
    r["state"] = "drawn"


def outlines(args, entries, rows, ref, placements):
    images = {}
    with (
        TTFont(args.font, fontNumber=0, lazy=True) as noto,
        TTFont(args.proof / font.PROOF, lazy=True) as proof,
    ):
        bank = gj_archive.catalog(noto, args.font)
        tip = posts.terminal(noto)
        for k, r in rows.items():
            if "recipe" not in r:
                continue
            glyph, gap = gj_fit.replay(entries[k], r["axis"], r["recipe"], bank)
            check(
                glyph.compile(None) == proof["glyf"][k].compile(None)
                and r["gap"] == gap,
                "Invalid original proof " + k,
            )
            r["initial"] = {
                field: r.pop(field)
                for field in (
                    "signature",
                    "warnings",
                    "state",
                    "whole",
                    "rank",
                    "scores",
                )
            }
            r["scores"] = r["initial"]["scores"]
            if k in gj_patch.PLANS or k in gj_adjust.PLANS:
                gj_patch.revise(r)
                glyph, r["gap"] = gj_patch.draw(r, entries[k], bank)
            elif k in placements:
                r["initial"]["recipe"] = r["recipe"]
                r["refit"] = placements[k]
                r["recipe"] = gj_balance.translate(r, r["refit"])
                glyph, r["gap"] = gj_fit.replay(
                    entries[k], r["axis"], r["recipe"], bank
                )
            proposal = gj_marks.repair(k, glyph, tip, impression(ref, r["gid"]))
            if proposal is not None:
                glyph, r["post"], r["signals"] = proposal
            images[k] = gj_compose.Proof(glyph)
            r["signature"] = gj_archive.signature(r, glyph)
    return images


def evaluate(args, out, entries, rows):
    ref = ft.Face(str(args.reference))
    placements = gj_balance.fit(args, rows, entries) if args.refit else {}
    print("Refit", len(placements), flush=True)
    images = outlines(args, entries, rows, ref, placements)
    font.write_subset(out, args.proof, entries, images, with_licenses=False)
    proof = ft.Face(str(out / font.PROOF))
    for k in images:
        r = rows[k]
        rescan(
            r,
            lambda size, slot=r["gid"]: impression(ref, slot, size),
            lambda size, slot=r["proof_gid"]: impression(proof, slot, size),
        )
    gj_eval.audit(
        entries,
        ref,
        list(rows.values()),
        lambda k: impression(proof, rows[k]["proof_gid"]),
    )


def run(args):
    entries = gj_match.registry(args.reference)
    rows = gj_archive.read(args.proof, entries, "gj-compose")
    with records.destination(args.dest, "gj-refine") as (out, meta):
        evaluate(args, out, entries, rows)
        counts = Counter(r["state"] for r in rows.values())
        reasons = Counter(w for r in rows.values() for w in r.get("warnings", ()))
        records.lines(out / "figures.jsonl", rows.values())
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
            "ink_per_mille",
            "signature",
        ]
        records.table(
            out / "figures.tsv",
            ["figure", "sequence", "reference_gid", *fields[3:], "warnings", "change"],
            (
                [
                    *(r.get(k, "") for k in fields),
                    ",".join(r.get("warnings", ())),
                    "、".join(
                        x
                        for x in (
                            r.get("patch", {}).get("label"),
                            "配置" if "refit" in r else "",
                            "庭" if "post" in r else "",
                        )
                        if x
                    ),
                ]
                for r in rows.values()
            ),
        )
        meta.update(
            font=HASHES["Serif"],
            reference=sha(args.reference),
            proof=sha(args.proof / "summary.json"),
            total=len(rows),
            full_reference=len(entries),
            states=dict(counts),
            drawn=counts["candidate"] + counts["flag"],
            changed=sum("post" in r for r in rows.values()),
            changes=sum("patch" in r for r in rows.values()),
            placements=sum("refit" in r for r in rows.values()),
            warnings=dict(reasons),
            sizes=SIZES,
            algorithms={
                m.__name__: sha(Path(m.__file__))
                for m in (
                    gj_marks,
                    gj_balance,
                    gj_adjust,
                    gj_strokes,
                    gj_fit,
                    gj_eval,
                    gj_archive,
                    posts,
                    gj_patch,
                    gj_signs,
                )
            }
            | {__name__: sha(Path(__file__))},
        )
    print("GJ", len(rows), dict(counts), dict(reasons), "uprights", meta["changed"])
