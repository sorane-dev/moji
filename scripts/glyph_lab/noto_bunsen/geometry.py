"""Correct local tangencies, reversals and contour directions in 4096-em glyphs.

Check both the signed quadratic contours and the saved, antialiased ink.
The short-segment test is shared with both Bunsen release pipelines.
"""

from __future__ import annotations

import csv
from collections import Counter
from copy import deepcopy
from io import BytesIO

import freetype as ft
import numpy as np
import pathops
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.removeOverlaps import ttfGlyphFromSkPath
from fontTools.ttLib.tables._g_l_y_f import Glyph

from bunsen_gothic.gothic_geometry import Outline
from bunsen_gothic.gothic_quality import fit_error, render, soft_iou
from bunsen_gothic.gothic_spikes import indices, marks, moves, neighbours
from bunsen_gothic.proof_metrics import verify_geometry

from .repertoire import FACES
from .static import EM, ORIGIN


def tangent_points(g, trial):
    """Find points lying on a nonadjacent stem edge, repeated points and short arms."""
    v = trial.xy
    after = np.arange(1, len(v) + 1)
    after[trial.ends] = np.r_[0, trial.ends[:-1] + 1]
    on = (trial.flags & 1) == 1
    main = set()
    for axis in (0, 1):
        x, y = v[:, axis], v[:, 1 - axis]
        lines = np.flatnonzero(on & on[after] & (x == x[after]))
        if not len(lines):
            continue
        a = np.minimum(y[lines], y[after[lines]])
        b = np.maximum(y[lines], y[after[lines]])
        onseg = (x[:, None] == x[lines]) & (y[:, None] >= a) & (y[:, None] <= b)
        onseg[lines, np.arange(len(lines))] = False
        onseg[after[lines], np.arange(len(lines))] = False
        main.update(np.flatnonzero(onseg.any(axis=1)).tolist())
    repeated = {p for p, num in Counter(g.coordinates).items() if num > 1}
    main.update(i for i, p in enumerate(g.coordinates) if p in repeated)
    tiny = np.flatnonzero(np.sum((v - v[after]) ** 2, axis=1) <= 24**2)
    extra = set(tiny.tolist() + after[tiny].tolist())
    return sorted(main) + sorted(extra - main)


def move(g, trial, points, radii, cost, *, alternate=False):
    best, change = cost(), None
    for r in radii:
        steps = ((0, r), (0, -r), (r, 0), (-r, 0))
        for i in points:
            xy = trial.xy[i].copy()
            for dx, dy in reversed(steps) if alternate else steps:
                trial.xy[i] = xy + (dx, dy)
                n = cost()
                if 0 <= n < best:
                    best, change = n, (i, (int(xy[0] + dx), int(xy[1] + dy)))
                if best == 0:
                    break
            trial.xy[i] = xy
            if best == 0:
                break
        if change:
            break
    if not change:
        return None
    h = deepcopy(g)
    i, value = change
    h.coordinates[i] = value
    h.recalcBounds(None)
    return h


def separate(g, alt):
    for _ in range(12):
        trial = Outline(g)
        if trial.hits() <= 0:
            break
        h = move(
            g, trial, tangent_points(g, trial), (1, 2, 3, 5), trial.hits, alternate=alt
        )
        if not h:
            break
        g = h
    return g


# Prefer a local adjustment over a change to the whole stroke.
def move_tip(g, i, alt):
    trial = Outline(g)

    def cost():
        return -1 if trial.hits() else len(indices(trial.xy, trial.ends))

    return move(
        g,
        trial,
        (i, *neighbours(g, i)),
        (1, 2, 3, 4, 6, 8, 12),
        cost,
        alternate=alt,
    )


def retract(g, alt):
    for _ in range(5):
        todo = marks(g)
        if not todo:
            break
        i = todo[0]

        h = move_tip(g, i, alt) if alt else None
        if h is None:
            for other, _ in moves(g, i):
                if len(marks(other)) < len(todo) and not Outline(other).hits():
                    h = other
                    break
        if h is None:
            h = move_tip(g, i, alt)
        if h is None:
            break
        g = h
    return g


def merge(g):
    p = pathops.Path()
    g.draw(p.getPen(), None)
    return ttfGlyphFromSkPath(pathops.simplify(p, clockwise=True))


def reverse(g):
    """Only change direction. Avoid re-rounding any implicit on-curve points."""
    p = pathops.Path()
    g.draw(p.getPen(), None)
    rings = list(p.contours)
    h = deepcopy(g)
    start = 0
    for ring, end in zip(rings, g.endPtsOfContours, strict=True):
        depth = sum(
            other.contains(ring.points[0]) for other in rings if ring is not other
        )
        if ring.clockwise != (depth % 2 == 0):
            for i in range(start + 1, end + 1):
                idx = end + start + 1 - i
                h.coordinates[i] = g.coordinates[idx]
                h.flags[i] = g.flags[idx]
        start = end + 1
    return h


def tiny_face(gs):
    """Use this edition's 4096-em scale and vertical origin."""
    fb = FontBuilder(EM, isTTF=True)
    glyphs = {".notdef": TTGlyphPen(None).glyph()} | {
        f"g{i}": g for i, g in enumerate(gs)
    }
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap({65: "g0"})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(
        {name: (EM, getattr(g, "xMin", 0)) for name, g in glyphs.items()}
    )
    fb.setupHorizontalHeader(ascent=ORIGIN, descent=ORIGIN - EM)
    fb.setupNameTable({"familyName": "study", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    buf = BytesIO()
    fb.save(buf)
    return ft.Face.from_bytes(buf.getvalue())


def candidate(g, winding, alt=False, union=False):
    if winding:
        return reverse(g)
    h = merge(g) if union else separate(g, alt)
    if Outline(h).hits():
        h = separate(merge(g), alt)
    if marks(h) and not Outline(h).hits():
        h = retract(h, alt)
    return h


def similarity(g, h):
    face = tiny_face([g, h])
    a, b = [render(face, i, 256, pad=64) for i in (1, 2)]
    score = soft_iou(a, b)
    if score < 0.998 or fit_error(a, b):
        return 0.0
    return score


def alternatives(g, winding):
    """Keep the first geometry that preserves both filled and unfilled regions."""
    for alt, union in ((False, False), (True, False), (False, True), (True, True)):
        yield candidate(g, winding, alt, union)
        if winding:
            return
    # A point resting on a horizontal or vertical stem can represent a join.
    # If separating it would lose a counter, extend by one unit and union.
    h = candidate(g, False)
    yield reverse(h)
    if len(g.coordinates) == len(h.coordinates):
        for i, (a, b) in enumerate(zip(g.coordinates, h.coordinates, strict=True)):
            if a != b:
                extended = deepcopy(g)
                extended.coordinates[i] = (2 * a[0] - b[0], 2 * a[1] - b[1])
                yield merge(extended)
    # A sub-unit sliver may collapse when the Boolean result is rounded
    # to TrueType coordinates, e.g. in GJ001806. Remove that zero-area ring.
    yield merge(merge(g))


def repair(g, winding):
    for h in alternatives(g, winding):
        try:
            verify_geometry(h)
        except ValueError:
            continue
        if score := similarity(g, h):
            return h, score
    raise ValueError("Could not restore geometry without changing ink")


def normalize(base, out):
    """Leave healthy contours, composite references and spacing glyphs alone."""
    statistics = {}
    changed = set()
    dest = out / "DATA" / f"{base.style}-repairs.tsv"
    with dest.open("w", encoding="utf8", newline="") as fp:
        log = csv.writer(fp, delimiter="\t", lineterminator="\n")
        log.writerow(["face", "gid", "defect", "iou_256"])
        for index, f in enumerate((base.mj, base.gj)):
            table = f["glyf"]
            stats = Counter()
            scores = []
            for gid, n in enumerate(f.getGlyphOrder()):
                g = table[n]
                if g.isComposite():
                    stats["composite"] += 1
                    continue
                if not g.numberOfContours:
                    stats["blank"] += 1
                    continue
                try:
                    verify_geometry(g)
                    stats["unchanged"] += 1
                    continue
                except ValueError as exc:
                    winding = "winding" in str(exc)
                kind = (
                    "winding"
                    if winding
                    else "contact"
                    if Outline(g).hits()
                    else "spike"
                )
                try:
                    h, score = repair(g, winding)
                except ValueError as exc:
                    raise ValueError(
                        f"{base.style} {FACES[index]} GID {gid} {n}"
                    ) from exc
                stats[kind] += 1
                if base.style == 'Sans' and index == 0:
                    from hashlib import sha256
                    print("repair",gid,kind,sha256(g.compile(table)).hexdigest()[:12],sha256(h.compile(table)).hexdigest()[:12], "%.8f"%score)
                scores.append(score)
                a, b = f["hmtx"][n]
                f["hmtx"][n] = (a, b + h.xMin - g.xMin)
                a, b = f["vmtx"][n]
                f["vmtx"][n] = (a, b + g.yMax - h.yMax)
                table[n] = h
                log.writerow([FACES[index], gid, kind, f"{score:.8f}"])
                if not index:
                    changed.add(gid)
            statistics[FACES[index]] = {
                "glyphs": dict(stats),
                "repairs": len(scores),
                "min_iou_256": round(min(scores, default=1.0), 8),
            }
            print(
                base.style,
                FACES[index],
                "outline checks",
                statistics[FACES[index]],
                flush=True,
            )
    return statistics, changed


def check_saved(font):
    """Validate composites in their rendered positions, but keep their references intact."""
    checked = 0
    table = font["glyf"]
    for n in font.getGlyphOrder():
        g = table[n]
        if g.isComposite():
            flat = Glyph()
            flat.coordinates, flat.endPtsOfContours, flat.flags = g.getCoordinates(
                table
            )
            flat.numberOfContours = len(flat.endPtsOfContours)
            flat.recalcBounds(None)
            verify_geometry(flat)
            continue
        if g.numberOfContours > 0:
            verify_geometry(g)
            checked += 1
    return checked
