"""Compose a named structure using two independently sourced Noto CFF parts."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from fontTools.ttLib import TTFont
from noto_parts import check, rings, sha

from .. import figure_checks as fc
from .. import geometry
from ..donors import cut, join
from ..mincho import regional
from ..mincho.quickproof.run import impression
from ..static import SCALE, assembled
from . import assembler, font, material, recipes, recognizer, records
from . import deconstructor as dc

MIN_SPACE = 3
MAX_SPACE = 24


@dataclass
class Choice:
    left: material.Donor
    right: material.Donor
    gap: int
    score: int
    glyph: object
    shift: int = 0


def distinct(pieces, side, char, form):
    by_outline = {}
    for d in pieces:
        if (d.side, d.part, d.form) == (side, char, form or ""):
            by_outline.setdefault(d.digest, d)
    return sorted(
        by_outline.values(), key=lambda p: (p.distance, p.ratio, p.gid, p.slots)
    )


def balance(left, gap):
    """Prefer an upright near the top line and a narrow, visible gap."""
    a, b, c, d = [round(t / SCALE) for t in dc.envelope(left)]
    return (
        abs(gap - 9) * 3 + abs(a - 37) + abs(b + 78) + abs(d - 835) + abs(c - 337) // 4
    )


def position(donor, paths, dx, glyphs):
    """Translate the original cubic strokes before rounding to the proof em."""
    if not dx:
        return paths
    cff = rings(glyphs[donor.source[2]])
    moved = assembled([cut(cff, donor.slots, dx, 0)])
    return list(dc.contours(moved))


def positions(parts, pieces, dx, glyphs):
    if dx == 0:
        return {d: pieces[d] for d in parts}
    result = {}
    for d in parts:
        paths = position(d, pieces[d], dx, glyphs)
        a, _, b, _ = dc.envelope(paths)
        if a >= 14 * SCALE and b <= 984 * SCALE:
            result[d] = paths
    return result


def readings(group):
    if group:
        face = geometry.tiny_face([dc.glyph(paths) for paths in group.values()])
        for i, d in enumerate(group, 1):
            yield d, impression(face, i, 512) >= 96


def proposals(shape, lefts, rights, pieces, glyphs):
    """Try every unchanged part before a small symmetric shift.

    Rank right-side legibility first, then balance. Compute the distance
    transform once per right, using the actual left ink including serifs.
    """
    for shift in (0, 6, 9, 12, 15, 18):
        left = positions(lefts, pieces, -shift, glyphs)
        right = positions(rights, pieces, shift, glyphs)
        if not left or not right:
            continue
        indices = {d: np.flatnonzero(mask) for d, mask in readings(left)}
        for r, mask in readings(right):
            distances = cv2.distanceTransform(
                (~mask).astype(np.uint8), cv2.DIST_C, 3
            ).ravel()
            fits = []
            for d, pixels in indices.items():
                if d.gid == r.gid or d.source[0] == r.source[0]:
                    continue
                gap = int(distances[pixels].min())
                if not MIN_SPACE <= gap <= MAX_SPACE:
                    continue
                glyph = dc.glyph(left[d] + right[r])
                fits.append(Choice(d, r, gap, balance(left[d], gap), glyph, shift))
            if not fits:
                continue
            fits.sort(key=lambda x: (x.score, x.left.gid, x.left.slots))
            face = geometry.tiny_face([x.glyph for x in fits])
            for j, trial in enumerate(fits, 1):
                found = recognizer.read(impression(face, j))
                if not found or found.shape != shape:
                    continue
                try:
                    geometry.verify_geometry(trial.glyph)
                except ValueError:
                    continue
                check(
                    trial.gap == assembler.gap(left[trial.left], right[r]),
                    "Inconsistent inter-part gap",
                )
                yield trial


def manifest(entry, pair):
    dest = "|".join(recipes.key(seq) for seq in entry["inputs"])
    return [
        dict(
            zip(
                recipes.FIELDS,
                [
                    dest,
                    str(i),
                    *d.source,
                    ",".join(map(str, d.slots)),
                    str(pair.shift if i == 2 else -pair.shift),
                    "0",
                    "-",
                    "-",
                    "0",
                    "0",
                    regional.CURRENT,
                ],
                strict=True,
            )
        )
        for i, d in enumerate((pair.left, pair.right), 1)
    ]


def evaluate(label, glyph, forms):
    item = forms.get(label)
    if not item or not item.probe:
        return "", "unlisted"
    return fc.measure(item, impression(geometry.tiny_face([glyph]), 1))


def assemble(plans, entries, pieces, catalog, forms):
    choices = {}
    held = {}
    skipped = {}
    rows = []
    for label, goal in plans.items():
        lefts = distinct(pieces, "left", goal.left.left, goal.left.head)
        rights = distinct(pieces, "right", goal.right, goal.top)
        if not lefts or not rights:
            held[label] = "left" if not lefts else "right"
            continue
        for pair in proposals(
            goal.left, lefts, rights, pieces, catalog[regional.CURRENT][1]
        ):
            if forms:
                observed, status = evaluate(label, pair.glyph, forms)
                if status != "match":
                    # Do not privilege a legible component with the wrong
                    # variant. Keep the first failed observation as evidence.
                    detail = skipped.setdefault(
                        label, [0, pair.left.gid, pair.right.gid, status, observed]
                    )
                    detail[0] += 1
                    continue
            recipe = manifest(entries[label], pair)
            try:
                # Rebuild from the production CFF reader before accepting.
                g = join([regional.piece(row, catalog)[1] for row in recipe])
                g.recalcBounds(None)
                check(g.compile(None) == pair.glyph.compile(None), "Changed CFF replay")
            except ValueError:
                continue
            choices[label] = pair
            rows.extend(recipe)
            break
        if label not in choices:
            held[label] = "checklist" if label in skipped else "fit"
    return choices, held, rows, skipped


def describe(out, plans, entries, choices, held, rows):
    gids = {k: i for i, k in enumerate(choices, 1)}
    records.table(
        out / "proposed-parts.tsv",
        recipes.FIELDS,
        ([r[f] for f in recipes.FIELDS] for r in rows),
    )
    records.lines(
        out / "choices.jsonl",
        (
            {
                "id": k,
                "tree": goal.tree(),
                "hold": held.get(k),
                "proof_gid": gids.get(k),
                **(
                    {
                        "left": choices[k].left.record(),
                        "right": choices[k].right.record(),
                        "gap": choices[k].gap,
                        "shift": choices[k].shift,
                        "balance": choices[k].score,
                    }
                    if k in choices
                    else {}
                ),
            }
            for k, goal in plans.items()
        ),
    )
    records.table(
        out / "composition.tsv",
        [
            "figure",
            "sequence",
            "proof_gid",
            "part",
            "head",
            "right",
            "form",
            "hold",
            "left_source",
            "right_source",
            "gap",
            "shift",
            "distance",
            "ratio",
        ],
        (
            [
                k,
                entries[k]["sequence"],
                gids.get(k),
                g.left.left,
                g.left.head,
                g.right,
                g.top,
                held.get(k, ""),
            ]
            + (
                [
                    " ".join(v.left.source),
                    " ".join(v.right.source),
                    v.gap,
                    v.shift,
                    v.right.distance,
                    v.right.ratio,
                ]
                if (v := choices.get(k))
                else [""] * 6
            )
            for k, g in plans.items()
        ),
    )


def compose(args):
    plans, entries, pieces = material.load(args)
    with records.destination(args.dest, "compose") as (out, meta):
        with TTFont(args.font, fontNumber=0, lazy=True) as f:
            catalog = {
                regional.CURRENT: (regional.mappings(f, args.font), f.getGlyphSet())
            }
            forms = fc.forms() if args.checklist else {}
            choices, held, rows, skipped = assemble(
                plans, entries, pieces, catalog, forms
            )
        records.table(
            out / "rejected.tsv",
            [
                "figure",
                "proposals",
                "first_left",
                "first_right",
                "reason",
                "observation",
                "result",
            ],
            (
                [k, *v, "replaced" if k in choices else "held"]
                for k, v in skipped.items()
            ),
        )
        describe(out, plans, entries, choices, held, rows)
        results = {
            k: assembler.Result(p.glyph, plans[k].left, "compose", {})
            for k, p in choices.items()
        }
        check(
            len({r.glyph.compile(None) for r in results.values()}) == len(results),
            "Different figures would share an outline",
        )
        count = 0
        if results:
            count = font.write(
                out,
                args.bank,
                entries,
                results,
                {k: r.requested for k, r in results.items()},
                with_licenses=False,
            )
        meta.update(
            bank=sha(args.bank / "summary.json"),
            checklist=sha(fc.TABLE) if args.checklist else None,
            replaced=sum(k in choices for k in skipped),
            targets=len(plans),
            proposed=len(choices),
            routes=count,
            held=dict(Counter(held.values())),
            algorithms={
                __name__: sha(Path(__file__)),
                material.__name__: sha(Path(material.__file__)),
            },
        )
        if args.verify and results:
            meta["verification"] = font.contrast(args.verify, entries, results)
    print(
        "Composed",
        len(choices),
        "of",
        len(plans),
        "without target contours. Held",
        held,
    )
    return int(args.strict and bool(held))
