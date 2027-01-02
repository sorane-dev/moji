"""Draw Japanese Noto glyphs only at approved MJ slots.

The component manifests enumerate whole CFF contours, in the pinned source
order. Positions are translations in the 1000-unit source em. Never fit a
curve from another font. Keep the other slots from the OFL baseline.
"""

from __future__ import annotations

import csv
from collections import Counter
from itertools import combinations, pairwise
from pathlib import Path

import pathops
from fontTools.pens.recordingPen import replayRecording
from noto_parts import ADDITIONS, assemble, check, rings, sha, unicode_map

from .repertoire import aliases, sequence
from .static import assembled, replace, to_tt

MAX_COMPONENTS = 6

PLANS = {
    "Sans": "ae92be9e5155a01b495aea5d7b34cebc7742bfa256956f6a6a30a7041c272d0f",
    "Serif": "0efc2a30791f93948542ec0c9cbefed5164cc9fb9bbb32bd7475f3a62a8b1161",
}


def recipes(style):
    src = Path(__file__).with_name(style + ".tsv")
    check(sha(src) == PLANS[style], "Unexpected component manifest")
    return read_recipes(src)


def read_recipes(src):
    rows = {}
    with src.open(encoding="utf8", newline="") as fp:
        for row in csv.DictReader(fp, delimiter="\t"):
            cp = ord(row["cp"])
            check(
                cp not in rows and len({row["cp"], row["first"], row["second"]}) == 3,
                "Invalid donor pair",
            )
            rows[cp] = tuple(
                (
                    ord(row[key]),
                    tuple(map(int, row[f"rings{i}"].split(","))),
                    int(row[f"x{i}"]),
                    int(row[f"y{i}"]),
                )
                for i, key in enumerate(("first", "second"))
            )
    return rows


def cut(source, ids, dx, dy):
    check(
        ids and tuple(sorted(set(ids))) == ids and 0 <= ids[0] <= ids[-1] < len(source),
        "Invalid contours",
    )
    return [
        (op, tuple((x + dx, y + dy) for x, y in points))
        for i in ids
        for op, points in source[i]
    ]


def join(components):
    """Require positive ink and check each pair, including nonadjacent pieces."""
    check(2 <= len(components) <= MAX_COMPONENTS, "Expected two to six components")
    ink = []
    for ops in components:
        p = pathops.Path()
        replayRecording(ops, p.getPen())
        check(p.area > 0, "Empty donor")
        ink.append(p)
    check(
        all(
            not pathops.op(a, b, pathops.PathOp.INTERSECTION).area
            for a, b in combinations(ink, 2)
        ),
        "Donor collision",
    )
    return assembled(components)


def separated(noto, style):
    """Fit the intact standalone 垔 beside 氵. The terminal in Noto's 湮
    alternate would meet the enclosure. Move the stems preserving their widths,
    and redistribute only the space between them and the terminal.
    """
    marks = (
        [
            (53, 282),
            (112, 345),
            (181, 414),
            (241, 472),
            (356, 521),
            (421, 586),
            (542, 654),
            (607, 719),
            (636, 744),
            (722, 766),
            (747, 777),
            (803, 830),
            (827, 871),
            (900, 944),
            (948, 964),
        ]
        if style == "Sans"
        else [
            (42, 260),
            (135, 330),
            (198, 393),
            (230, 427),
            (359, 512),
            (422, 575),
            (467, 567),
            (531, 631),
            (546, 643),
            (608, 705),
            (629, 719),
            (670, 729),
            (712, 740),
            (748, 757),
            (786, 787),
            (800, 831),
            (865, 896),
            (958, 963),
        ]
    )

    def pos(x, y):
        if style == "Sans" and 460 <= x <= 536 and y <= 288:
            return x + 121
        if style == "Serif" and y <= 300 and 466 <= x <= 565:
            return x + 100
        for (a, u), (b, v) in pairwise(marks):
            if a <= x <= b:
                return u + round((x - a) * (v - u) / (b - a))
        raise ValueError(f"Unexpected point {x},{y}")

    source = noto.getGlyphSet()
    cmap = noto.getBestCmap()
    left = cut(
        rings(source[cmap[ord("湮")]]), (0, 1, 2), -10 if style == "Serif" else -8, 0
    )
    right = [
        (
            op,
            tuple(
                (
                    pos(x, y) + (10 if style == "Serif" else 0),
                    y + 6 if style == "Serif" else y,
                )
                for x, y in pts
            ),
        )
        for path in rings(source[cmap[ord("垔")]])
        for op, pts in path
    ]
    return join([left, right])


def open_bars(noto, ch):
    """Widen the aperture on the Sans alternates of 日 and 明."""
    if ch == "日":
        lower, upper, frame = rings(noto.getGlyphSet()[noto.getBestCmap()[ord(ch)]])
        # Join the two counters at the right. Preserve stroke widths and
        # close up the flank spacing by six units on each side.
        inner = [
            upper[0],
            upper[1],
            upper[2],
            lower[2],
            lower[3],
            ("lineTo", ((253, 352),)),
            ("lineTo", ((680, 352),)),
            ("lineTo", ((680, 426),)),
            ("closePath", ()),
        ]
        return assembled(
            [
                [
                    (op, tuple((x + (6 if x < 500 else -6), y) for x, y in pts))
                    for op, pts in ring
                ]
                for ring in [inner, frame]
            ]
        )
    source = rings(noto.getGlyphSet()[unicode_map(noto)[ord("明"), 0xE0101]])
    # The open bars of 月 end just before the right side.
    moon = [
        (op, tuple((800 if x in (818, 820) else x, y) for x, y in pts))
        for op, pts in source[3]
    ]
    return join([cut(source, (0, 1, 2), -4, 0), cut([moon], (0,), 4, 0)])


def simple_slots(font, target):
    """Avoid variants, shared GIDs and jp90 alternatives when using a whole body."""
    table = font["GSUB"].table
    feat = next(
        r.Feature for r in table.FeatureList.FeatureRecord if r.FeatureTag == "jp90"
    )
    avoid = set()
    for i in feat.LookupListIndex:
        for sub in table.LookupList.Lookup[i].SubTable:
            avoid.update(sub.mapping)
            avoid.update(sub.mapping.values())
    selectors = {k[0] for k in target if len(k) > 1}
    return {
        keys[0][0]: name
        for name, keys in aliases(target).items()
        if len(keys) == 1
        and len(keys[0]) == 1
        and name not in avoid
        and keys[0][0] not in selectors
    }


def draw(base, target, noto, selected):
    font = base.mj
    style = base.style
    source = noto.getBestCmap()
    glyphs = noto.getGlyphSet()
    variants = unicode_map(noto)
    eligible = simple_slots(font, target)
    ledger = {}

    def put(cp, g, method, sources):
        key = (cp,) if type(cp) is int else cp
        name = target[key]
        check(name not in ledger, f"Two replacements at {sequence(key)}")
        replace(font, name, g)
        ledger[name] = (method, sources)

    for cp, plan in recipes(style).items():
        check(cp not in source and cp in eligible, f"Ambiguous part target {cp:X}")
        halves = [cut(rings(glyphs[source[c]]), ids, dx, dy) for c, ids, dx, dy in plan]
        put(cp, join(halves), "parts", " + ".join(f"U+{c:04X}" for c, *_ in plan))

    for ch, pair in ADDITIONS.items():
        check(
            ord(ch) not in source and ord(ch) in eligible, f"Ambiguous hand target {ch}"
        )
        desc = " + ".join(f"U+{ord(c):04X}" for c in pair)
        if ch == "𠮭":
            desc += " + U+7684 U+E0101"
        put(ord(ch), assembled(assemble(noto, style, ch)), "parts-manual", desc)

    for key, cid in selected.items():
        put(key, to_tt(glyphs[cid].draw), "linked", cid)

    cp = 0x6E6E
    check(target[cp,] == target[cp, 0xE0102], "湮 default")
    cid = variants[cp, 0xE0101]
    put(cp, to_tt(glyphs[source[cp]].draw), "variant", source[cp])
    if style == "Sans":
        # Use the same water radical as in the default and the closed turn from the alternate.
        water = cut(rings(glyphs[source[cp]]), (0, 1, 2), 0, 0)
        earth = cut(rings(glyphs[cid]), (3, 4, 5, 6, 7), 0, 0)
        put(
            (cp, 0xE0104),
            join([water, earth]),
            "variant-parts",
            source[cp] + " + " + cid,
        )
        for ch, vs in (("日", 0xE0102), ("明", 0xE0103)):
            body = source[ord(ch)]
            put(ord(ch), to_tt(glyphs[body].draw), "variant", body)
            used = body if ch == "日" else variants[ord(ch), 0xE0101]
            put((ord(ch), vs), open_bars(noto, ch), "terminal", used)
    else:
        put((cp, 0xE0104), to_tt(glyphs[cid].draw), "variant", cid)
    put((cp, 0xE0103), separated(noto, style), "variant-parts", "U+6E6E + U+5794")

    # One native character can supply a complete body. Do not carry across
    # unrelated codepoints or copy aliases from another CMap.
    bodies = {
        cp: source[cp]
        for cp in eligible.keys() & source.keys()
        if 0x3400 <= cp <= 0x9FFF or 0x20000 <= cp <= 0x2EE5F
    }
    used = Counter(bodies.values())
    for cp, cid in sorted(bodies.items()):
        if used[cid] == 1:
            put(cp, to_tt(glyphs[cid].draw), "body", cid)
    return ledger
