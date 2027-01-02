"""Compose two Noto Serif components and re-read the resulting character."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product

import pathops
from bunsen_gothic.proof_metrics import losses
from noto_parts import check

from .. import geometry, gj_check
from ..donors import cut, join
from ..mincho import regional
from ..static import SCALE, assembled
from . import assembler, recipes
from . import deconstructor as dc
from .gj_parts import Piece, proportions, render, residual, tile_cost
from .pairing import box, segments

SHIFTS = (0, 6, -6, 12, -12, 18, -18)
FINE = tuple(range(-24, 25, 3))
MAX_CANDIDATES = 24
MIN_GAP = 4
MAX_GAP = 32


@dataclass
class Study:
    reading: object
    parts: tuple[Piece, Piece]
    delta: tuple[tuple[int, int], tuple[int, int]]
    gap: int
    cost: int
    glyph: object
    whole: int
    warnings: tuple[str, ...]


def moves(axis, shift):
    if axis == "⿰":
        return (-shift, 0), (shift, 0)
    return (0, shift), (0, -shift)


def trials(reading, masks, source):
    alternatives = [
        list(source.nominees(reading.axis, j, masks[j], group))
        for j, group in enumerate(reading.matches)
    ]
    original = list(map(box, masks))
    for a, b in product(*alternatives):
        if a.gid == b.gid or a.source(source.names)[0] == b.source(source.names)[0]:
            continue
        if not proportions(reading.axis, original, (a.shape, b.shape)):
            continue
        for shift in SHIFTS:
            cost = a.rank + b.rank + abs(shift) * 158
            yield cost, (a, b), moves(reading.axis, shift)


def reread(axis, image, sides):
    """Both independent, saved masks must survive in the same arrangement."""
    for pair in segments(image, axis):
        if all(residual(x, y) <= 40 for x, y in zip(pair, sides, strict=True)):
            return True
    return False


def geometry_of(ops):
    """No collision, contact or silently discarded contour."""
    glyph = join(ops)
    glyph.recalcBounds(None)
    check(
        11 * SCALE <= glyph.xMin
        and glyph.xMax <= 989 * SCALE
        and -104 * SCALE <= glyph.yMin
        and glyph.yMax <= 856 * SCALE,
        "Outer margin",
    )
    parts = [assembled([item]) for item in ops]
    gap = assembler.gap(*[list(dc.contours(g)) for g in parts])
    check(MIN_GAP <= gap <= MAX_GAP, "Inter-part gap")
    geometry.verify_geometry(glyph)
    return glyph, parts, gap


def warnings(original, preview):
    """Independent high-resolution checks. Do not make an automatic approval."""
    flags = []
    if gj_check.counts(original) != gj_check.counts(preview):
        flags.append("topology")
    if any(losses(original, preview)):
        flags.append("loss")
    if any(losses(preview, original)):
        flags.append("extra")
    return flags


def fit(source, reference, readings):
    if not readings:
        return None, "split"
    gid = readings[0].subject.gid
    original = reference(gid)
    ref256 = reference(gid, 256)
    goals = []
    for reading in readings:
        masks = reading.subject.read(reference, reading.axis)
        for cost, pieces, delta in trials(reading, masks, source):
            goals.append((cost, pieces, delta, reading))
    stage = "parts" if not goals else "fit"
    best = None
    tested = 0
    for cost, pieces, delta, reading in sorted(goals, key=lambda r: r[0]):
        if best and cost > best[0]:
            break
        try:
            ops = [
                cut(source.contours(part.gid), part.rings, *move)
                for part, move in zip(pieces, delta, strict=True)
            ]
            glyph, parts, gap = geometry_of(ops)
        except (ValueError, pathops.PathOpsError):
            continue
        stage = "structure"
        tested += 1
        if tested > MAX_CANDIDATES:
            break
        proof, a, b = render([glyph, *parts])
        if gj_check.counts(original) != gj_check.counts(proof) or not reread(
            reading.axis, proof, (a, b)
        ):
            continue
        distance = tile_cost(proof, original)
        flags = warnings(ref256, render([glyph], 256)[0])
        if distance > 32_000:
            flags.append("whole")
        rank = cost + distance // 2 + 75 * abs(gap - 13) + 15000 * len(flags)
        if best is None or rank < best[0]:
            best = (
                rank,
                Study(reading, pieces, delta, gap, cost, glyph, distance, tuple(flags)),
            )
    return (best[1], "drawn") if best else (None, stage)


def manifest(pair, entry, names):
    key = recipes.key(entry["inputs"][0])
    return [
        dict(
            zip(
                recipes.FIELDS,
                [
                    key,
                    str(slot),
                    *p.source(names),
                    ",".join(map(str, p.rings)),
                    str(move[0]),
                    str(move[1]),
                    "-",
                    "-",
                    "0",
                    "0",
                    regional.CURRENT,
                ],
                strict=True,
            )
        )
        for slot, (p, move) in enumerate(zip(pair.parts, pair.delta, strict=True), 1)
    ]


def replay(entry, order, rows, catalog):
    """Accept only intact subsets, verified regional identities and a translation."""
    check(len(rows) == 2 and order in ("⿰", "⿱"), "Expected a binary GJ recipe")
    check(
        rows[0]["donor"] != rows[1]["donor"] and rows[0]["cid"] != rows[1]["cid"],
        "Require distinct donors",
    )
    shifts = tuple((int(r["x"]), int(r["y"])) for r in rows)
    check(shifts in [moves(order, d) for d in FINE], "Unrecognized shift")
    ops = []
    for i, r in enumerate(rows, 1):
        check(
            r["keys"] == recipes.key(entry["inputs"][0])
            and r["slot"] == str(i)
            and r["version"] == regional.CURRENT
            and r["rings"] != "*"
            and r["axis"] == r["knots"] == "-"
            and r["dx"] == r["dy"] == "0",
            "Not a GJ component",
        )
        ops.append(regional.piece(r, catalog)[1])
    glyph, parts, gap = geometry_of(ops)
    proof, *actual = render([glyph, *parts])
    check(reread(order, proof, actual), "Replayed parts are inseparable")
    return glyph, gap
