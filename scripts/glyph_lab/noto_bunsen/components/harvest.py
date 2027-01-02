"""Search other Noto ideographs for unmoved, intact left and right components.

The plan only supplies part names. Neither the target drawing nor any font
used to produce the plan is required. Raster matches are proposals only:
the original CFF slots must independently reproduce the entire mask.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from noto_parts import HASHES, sha

from .. import geometry
from ..mincho.quickproof.run import impression
from ..static import EM
from . import (
    assembler,
    boundaries,
    forms,
    identify,
    library,
    material,
    orientation,
    profiles,
    recognizer,
    records,
)
from . import deconstructor as dc

SHORTLIST = 50
RESIDUAL = 40


def sides(ink):
    """Admit a possible left neighbour, including sides that interlock."""
    for left in boundaries.islands(ink):
        x, _, w, h = cv2.boundingRect((left >= 68).astype(np.uint8))
        if x + w > 121:
            break
        if x >= 40 or w < 14 or h < 62:
            continue
        right = ink - left
        a, _, u, v = cv2.boundingRect((right >= 68).astype(np.uint8))
        if 25 <= a <= 100 and u >= 34 and v >= 80 and a + u >= 126 and a - x - w >= -29:
            yield right


def corpus(names, render, shapes):
    lefts = {}
    keys = []
    tiles = []
    for gid in names:
        ink = render(gid)
        found = recognizer.read(ink)
        if found and found.shape in shapes:
            lefts[gid] = found.shape
        for offset, mask in enumerate(sides(ink)):
            keys.append((gid, offset))
            tiles.append(profiles.crop(mask))
    return lefts, keys, np.stack(tiles)


def left_parts(font, names, lefts):
    vectors = {}
    items = {
        gid: dc.split(library.outline(font, gid, "noto"), s, vectors)
        for gid, s in lefts.items()
    }
    held = library.isolate(items, vectors)
    for gid, item in items.items():
        if gid in held:
            continue
        part = item.pieces[0]
        shape = item.shape
        points = part.placed(vectors)
        yield material.Donor(
            "left",
            shape.left,
            shape.head,
            gid,
            names[gid],
            part.slots,
            dc.digest(points),
        )


def shortlist(tiles, query):
    """Maintain at most 50 proposals per name while scanning the corpus."""
    best = [[] for _ in query]
    for first in range(0, len(tiles), 192):
        batch = profiles.encode(tiles[first : first + 192])
        costs = profiles.distances(query, batch, (batch * batch).sum(1))
        for row, d in zip(best, costs, strict=True):
            for j in profiles.lowest(d, SHORTLIST):
                row.append((int(d[j]), first + int(j)))
            row.sort()
            del row[SHORTLIST:]
    return [[j for _, j in row] for row in best]


def partitions(paths, ink):
    """Search whole contours in the same coordinate frame as the mask."""
    centres = [sum(dc.bounds(p)[::2]) for p in paths]
    x, y, w, h = cv2.boundingRect((ink >= 100).astype(np.uint8))
    for c in sorted(set(centres))[1:]:
        keep = tuple(i for i, z in enumerate(centres) if z >= c)
        a, b, r, t = dc.envelope([paths[i] for i in keep])
        if (
            abs(round(4 + a * 160 / EM) - x) > 10
            or abs(round((r - a) * 160 / EM) - w) > 10
        ):
            continue
        if (
            abs(round(145 - t * 160 / EM) - y) > 12
            or abs(round((t - b) * 160 / EM) - h) > 12
        ):
            continue
        yield keep


def prove(paths, ink):
    # Some CFF-to-quadratic conversions leave a degenerate contour.
    # Both sides must be restorable without discarding source geometry.
    if any(len(path) < 3 for path in paths):
        return None, "geometry"
    tries = list(partitions(paths, ink))
    if not tries:
        return None, "partition"
    options = [dc.glyph([paths[i] for i in slots]) for slots in tries]
    face = geometry.tiny_face(options)
    target = ink >= 112
    costs = []
    for j in range(len(tries)):
        ref = impression(face, j + 1) >= 112
        score = int((target ^ ref).sum()) * 1000 // max(1, int((target | ref).sum()))
        costs.append((score, j))
    residual, j = min(costs)
    if residual > RESIDUAL:
        return None, "residual"
    slots = tries[j]
    right = [paths[i] for i in slots]
    left = [p for i, p in enumerate(paths) if i not in slots]
    try:
        geometry.verify_geometry(options[j])
        geometry.verify_geometry(dc.glyph(left))
        if assembler.gap(left, right) < 2:
            return None, "contact"
    except ValueError:
        return None, "geometry"
    return (slots, dc.digest(right), impression(face, j + 1), residual), ""


def regional_shortlist(tiles, labels, index):
    """Let the regional templates of one side compete for the same 50 slots."""
    groups = {ch: [] for ch in labels}
    for i, (ch, _) in enumerate(index.entries):
        if ch in groups:
            groups[ch].append(i)
    legs = [i for ids in groups.values() for i in ids]
    query = index.vectors[legs]
    starts = np.cumsum([0] + [len(ids) for ids in groups.values()][:-1])
    best = [[] for _ in groups]
    for first in range(0, len(tiles), 192):
        batch = orientation.encode(tiles[first : first + 192], soft=index.soft)
        costs = profiles.distances(query, batch, (batch * batch).sum(1))
        for row, d in zip(
            best, np.minimum.reduceat(costs, starts, axis=0), strict=True
        ):
            row.extend(
                (int(d[j]), first + int(j)) for j in profiles.lowest(d, SHORTLIST)
            )
            row.sort()
            del row[SHORTLIST:]
    return [[j for _, j in row] for row in best]


def right_parts(
    font,
    names,
    render,
    goals,
    keys,
    tiles,
    rejections,
    *,
    regional_font=None,
    soft=False,
):
    native = identify.alphabet(font)
    angular = regional_font is not None
    if angular:
        native, _ = orientation.expand(
            native, font, regional_font, prefer_unified=soft
        )
    # Apply the same five-face exclusions to the *recognition* templates.
    alphabet = [(ch, gid) for ch, gid in native if gid in names]
    lookup = dict(alphabet)
    labels = sorted({c for c, _ in goals if c in lookup})
    if not labels:
        return
    if angular:
        index = orientation.Index.create(alphabet, render, soft=soft)
        groups = regional_shortlist(tiles, labels, index)
    else:
        queries = profiles.encode(
            np.stack([profiles.crop(render(lookup[c])) for c in labels])
        )
        groups = shortlist(tiles, queries)
        index = profiles.Index.create(alphabet, render)
    pending = []
    for char, group in zip(labels, groups, strict=True):
        for j, hits in zip(group, index.search(tiles[group]), strict=True):
            gid, i = keys[j]
            if not qualified(hits, char, angular=angular):
                rejections["reading"] += 1
                continue
            mask = list(sides(render(gid)))[i]
            shape = forms.observe(char, mask)
            if (char, shape) not in goals:
                rejections["form"] += 1
                continue
            paths = list(dc.contours(library.outline(font, gid, "noto")))
            result, reason = prove(paths, mask)
            if not result:
                rejections[reason] += 1
                continue
            slots, key, image, residual = result
            pending.append((char, shape, gid, slots, key, image, residual))
    # Re-read the extracted quadratics against the entire alphabet.
    matches = index.search([profiles.crop(row[5]) for row in pending])
    for item, hits in zip(pending, matches, strict=True):
        char, shape, gid, slots, key, image, _ = item
        if (
            not qualified(hits, char, angular=angular)
            or forms.observe(char, image) != shape
        ):
            rejections["reread"] += 1
            continue
        yield material.Donor(
            "right",
            char,
            shape or "",
            gid,
            names[gid],
            slots,
            key,
            hits[0].score,
            profiles.ratio(hits[0].score, hits[1].score),
        )


def qualified(hits, char, *, angular=False):
    if angular:
        return (
            len(hits) >= 2
            and hits[0].char == char
            and orientation.accepted(hits[0], hits[1])
        )
    return (
        len(hits) >= 2
        and hits[0].char == char
        and hits[0].score <= identify.FIT
        and profiles.ratio(hits[0].score, hits[1].score) <= identify.MARGIN
    )


def undominated(parts):
    groups = {}
    for d in dict.fromkeys(parts):
        groups.setdefault((d.gid, d.side, d.part, d.form), []).append(d)
    return [
        d
        for group in groups.values()
        for d in group
        if not any(
            set(alt.slots) < set(d.slots)
            and alt.distance <= d.distance
            and alt.ratio <= d.ratio
            for alt in group
        )
    ]


def harvest(args):
    plans, entries = material.select(args.target, args.registry, args.selection)
    names, excluded = material.inventory(args.font, entries)
    face = ft.Face(str(args.font))

    def render(gid):
        return impression(face, gid)

    soft = args.matcher == "soft"
    angular = args.matcher in ("angular", "soft")
    rejected = Counter()
    with records.destination(args.dest, "harvest") as (out, meta):
        records.lines(
            out / "targets.jsonl",
            ({"id": k, "tree": goal.tree()} for k, goal in plans.items()),
        )
        lefts, keys, tiles = corpus(names, render, {v.left for v in plans.values()})
        print(
            "Scanned",
            len(names),
            "other source slots,",
            len(keys),
            "possible right sides",
            flush=True,
        )
        goals = {(v.right, v.top) for v in plans.values()}
        with TTFont(args.font, fontNumber=0, lazy=True) as font:
            library.credits(font, args.font, "noto", out)
            parts = list(left_parts(font, names, lefts))
            parts.extend(
                right_parts(
                    font,
                    names,
                    render,
                    goals,
                    keys,
                    tiles,
                    rejected,
                    regional_font=args.font if angular else None,
                    soft=soft,
                )
            )
        # A neighbouring mark can travel with a side and still win the same
        # reading. Keep the better, smaller set of paths when both qualify.
        donors = undominated(parts)
        records.lines(out / "parts.jsonl", (d.record() for d in donors))
        records.table(
            out / "parts.tsv",
            [
                "side",
                "part",
                "form",
                "gid",
                "char",
                "region",
                "cid",
                "contours",
                "distance",
                "ratio",
                "digest",
            ],
            (
                [
                    d.side,
                    d.part,
                    d.form,
                    d.gid,
                    *d.source,
                    ",".join(map(str, d.slots)),
                    d.distance,
                    d.ratio,
                    d.digest,
                ]
                for d in donors
            ),
        )
        counts = Counter((d.side, d.part, d.form) for d in donors)
        meta.update(
            font=HASHES["Serif"],
            registry=sha(args.registry),
            targets=len(plans),
            donors=len(donors),
            examined=len(names),
            excluded=excluded,
            isolations=len(keys),
            kept=[[*k, v] for k, v in sorted(counts.items())],
            rejected=dict(rejected),
            matcher=args.matcher,
            limits={
                "distance": orientation.LIMIT if angular else identify.FIT,
                "ratio": orientation.MARGIN if angular else identify.MARGIN,
                "residual": RESIDUAL,
                "shortlist": SHORTLIST,
            },
            algorithms={
                m.__name__: sha(Path(m.__file__))
                for m in (
                    material,
                    profiles,
                    orientation,
                    boundaries,
                    forms,
                    identify,
                    recognizer,
                    dc,
                )
            }
            | {__name__: sha(Path(__file__))},
        )
    print(
        "Excluded",
        len(excluded),
        "target slots. Kept",
        len(donors),
        "parts for",
        len(plans),
        "figures",
        dict(counts),
    )
