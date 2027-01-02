"""Rebuild MJ assignments from frozen, reviewable manifests and OFL outlines.

The inputs are five pinned OFL fonts. Slot assignments preserve the
aliases and selector assignments of 004.
"""

from __future__ import annotations

import csv
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import uharfbuzz as hb
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from noto_parts import (
    ADDITIONS,
    ROOT,
    assemble,
    check,
    original,
    rings,
    sha,
    shape,
    unicode_map,
)

from .. import supplements
from ..donors import cut, join, read_recipes, recipes, separated
from ..repertoire import HINTS, read_pairs, sequence
from ..static import EM, ORIGIN, SCALE, assembled, rotations, to_tt
from . import regional
from .variants import FITTED, fit_component, fitted, special

HERE = Path(__file__).parent
LATIN = "NotoSerif-Regular.ttf"
CJK = "NotoSerifCJK-Regular.ttc"
LATIN_SHA = "9d7583b7dc9e812afd32a14280c5cac3160012efe50c8d08938f4fea266ff67f"
TABLES = {
    "bridges-400.tsv": "21f15d393c54c0b83d0870ca42744b04f698027c081b9c4f9c7f2d740c360243",
    "sweeps-400.tsv": "c45ea62346e0bfcea8537acdd7fffecc4ae69b0facffa4e9e9b5897ea05707a0",
    "food-400.tsv": "abcc8a334bd7c8d4898f1b4fcd037615724e65087365e8750531b67e659f1860",
    "posts-400.tsv": "79d98e110087d84c8891fca52d171b59c0a8c6f52f3cb528de16b5b2af0852d5",
    "speech-400.tsv": "6623bc488ea490576bc0a34f4d9eb5f0f66c154fd23603481cf51f7cc40f4f0c",
    "shoulders-400.tsv": "40fe360b93a9ddb885da02540eca23f97fd6f1bbc5c0da02b9cce06ea2f20682",
    "crowns-400.tsv": "af1e92160448703c5c52300053b052924cbd668d753fd2bc04c899a8e4a5db5e",
    "balance-400.tsv": "4f21f20a46ecadeafc15edc02b6dba5a5fa658181daaf19fe5100f68bead1035",
    "compatibility.tsv": "42ac59bbb026a4f99cf6954512cdac4eea4c78564a49ce3a59dfcb4e57fb4312",
    "order.txt": "93d63a3adb5ff7332aa402bbd72de51bc3f000250dd4fe0c319b2581461768d7",
    "parts-006.tsv": "117cc298de9bcfe2b91427c53cab73b9b8cc4ae6b27abbeaf6c05cc251fda8a7",
    "regional.tsv": "68f2a9f4f8dea481e60f23d1b3acdcec85c3093b02a68fb4b9e8e3a7965f86cc",
    "fitted.tsv": "b83ee2577589222b711f67a64b215f5a5e5b96f057112d85c2430191537495c9",
    "body.txt": "4e448de6ff6c667d7efa91ba232730b9293e6f1697f02aa9bb79d239bf41b880",
    "symbols.tsv": "58406402f417d8a7c488d89a0aa1e7d0f1568f26b766ad2a136656e1f0431966",
    "routes.tsv": "b9edfa8cfc2e3a440c423e46adc8095d7b66a6a06313104bd28253cff7a19141",
    "jp90.tsv": "e2efafdd11154067ca7a989b3351c58d883eb976db5e7b525a518fe3f8f391f4",
    "parts.tsv": "d30b3f2214acbd5311e3d7cf3916d317916fc5574c454fc1aa507e0427fa1a01",
}
PAIRS = ROOT / "data/backward-compat-pup.json"
PAIRS_SHA = "8c6f2f7c73392ed28903302db81cb40fda4f4007ad6f0a7f11656387159e31f3"
EXTRA = (supplements.ADMIN, supplements.KANA["Serif"], "OFL.txt")
VOICED = tuple((ord(c), 0x3099) for c in "あいえおんアイエオン")


SEPARATED = "湮 + 垔"


# Only assignments resolved from pinned inputs are valid. Unencoded
# kana and vertical forms are subject to the same source restrictions.
MJ_METHODS = frozenset(
    {
        "notdef",
        "space",
        "hint",
        "body",
        "extra-cjk",
        "extra-latin",
        "extra-width",
        "extra-vertical",
        "mapped",
        "linked",
        "registered",
        "jp90",
        "jis",
        "svs",
        "manual",
        "water",
        "custom",
        "noto-alt",
        "cjk",
        "latin",
        "compose",
        "kana",
        "kana-mark",
        "latin-mark",
        "vert",
        "hentaigana",
        "name",
        "detail",
        "parts",
        "parts-005",
        "parts-fit",
        "parts-006",
        "parts-fit-006",
        "parts-triple-006",
        "parts-quad-006",
        "parts-five-006",
        "parts-six-006",
        *("region-" + code for code in regional.REGIONS),
    }
)
GJ_METHODS = frozenset({"notdef", "space", "gj-original"})


def verify_sources(entries, face):
    methods = {"MJ": MJ_METHODS, "GJ": GJ_METHODS}[face]
    for method, source in entries:
        check(method in methods and source.strip(), f"Unknown {face} source: {method}")


def reassembled(method, source):
    """Contour recipes. Two other 'water' entries are direct Noto glyphs."""
    return (
        method.startswith("parts")
        or method == "custom"
        or (method == "water" and source == SEPARATED)
    )


def read_tables():
    for name, digest in TABLES.items():
        check(sha(HERE / name) == digest, f"Changed plan: {name}")
    check(sha(PAIRS) == PAIRS_SHA, "Unexpected PUP table")
    return read_pairs(PAIRS.read_bytes())


def rows(file):
    with (HERE / file).open(encoding="utf8", newline="") as fp:
        yield from csv.DictReader(fp, delimiter="\t")


def parse(value):
    return tuple(int(x, 16) for x in value.split("+"))


def group(value):
    return tuple(parse(x) for x in value.split("|"))


def feature(font, tag):
    gsub = font["GSUB"].table
    return {
        a: b
        for feat in gsub.FeatureList.FeatureRecord
        if feat.FeatureTag == tag
        for i in feat.Feature.LookupListIndex
        for sub in gsub.LookupList.Lookup[i].SubTable
        for a, b in getattr(sub, "ExtSubTable", sub).mapping.items()
    }


class Tables(dict):
    """Mutable glyph and metric tables for the existing 004 drawing tools."""

    def getGlyphOrder(self):
        return list(self["glyf"])


@dataclass
class Plan:
    glyphs: dict = field(default_factory=dict)
    keys: dict = field(default_factory=dict)
    horizontal: dict = field(default_factory=dict)
    vertical: dict = field(default_factory=dict)
    vert: dict = field(default_factory=dict)
    voiced: dict = field(default_factory=dict)
    origins: dict = field(default_factory=dict)
    shifts: dict = field(default_factory=dict)
    # For carrying layout adjustments through from Noto to the new glyph order.
    donors: dict = field(default_factory=dict)

    purposes: dict = field(default_factory=dict)
    drawings: dict = field(default_factory=dict)

    western: dict = field(default_factory=dict)
    widths: dict = field(default_factory=dict)

    def reserve(self, keys=()):
        n = f"g{len(self.glyphs)}" if self.glyphs else ".notdef"
        for k in keys:
            check(k not in self.keys, f"Duplicate destination: {sequence(k)}")
            self.keys[k] = n
        self.glyphs[n] = None
        self.horizontal[n] = self.vertical[n] = (EM, 0)
        return n

    def put(self, keys, glyph, route, source, *, width=EM):
        name = self.reserve(keys)
        glyph.recalcBounds(None)
        self.glyphs[name] = glyph
        self.horizontal[name] = (width, glyph.xMin)
        self.vertical[name] = (EM, ORIGIN - glyph.yMax)
        self.origins[name] = (route, source)
        return name

    def place(self):
        # After repair: relative geometry and the source's stroke widths
        # stay bit-identical. Keep advance and vertical origin unchanged.
        for name, (dx, dy) in self.shifts.items():
            g = self.glyphs[name]
            g.coordinates.translate((dx, dy))
            g.recalcBounds(None)
            check(
                0 < g.xMin < g.xMax < EM and -650 < g.yMin < g.yMax < 3730,
                f"Misplaced glyph {name}",
            )
            self.horizontal[name] = (EM, g.xMin)
            self.vertical[name] = (EM, ORIGIN - g.yMax)

    def tables(self):
        """Expose the same insertion interface as the 004 supplemental builders."""
        return Tables(
            {
                "glyf": self.glyphs,
                "hmtx": self.horizontal,
                "vmtx": self.vertical,
                "name": SimpleNamespace(names=[]),
            }
        )


def inherited_pairs():
    """Keep the original trial reproducible when a component has been redrawn.

    The shared 004 recipes also serve other builds. Only the explicit 006/007
    replacement of a default character can retire its 004 pair here.
    """
    revised = {
        cp
        for file in ("parts-006.tsv", "regional.tsv")
        for row in rows(file)
        if row.get("slot", "1") == "1"
        for cp, *vs in group(row["keys"])
        if not vs
    }
    return {cp: pair for cp, pair in recipes("Serif").items() if cp not in revised}


def ideographs(plan, noto, *, wanted=None):
    """Draw all non-regional ideographs, or a selection of exact inputs."""
    cmap, uvs, old = noto.getBestCmap(), unicode_map(noto), feature(noto, "jp90")
    glyphs = noto.getGlyphSet()
    body = "".join((HERE / "body.txt").read_text(encoding="utf8").split())
    check(len(body) == 19164 and body == "".join(sorted(set(body))), "Invalid body")
    for c in map(ord, body):
        if wanted is not None and (c,) not in wanted:
            continue
        cid = cmap[c]
        plan.put([(c,)], to_tt(glyphs[cid].draw), "body", cid)

    custom = {k: (src, g) for k, src, g in special(noto)}
    water = {
        (0x6E6E, 0xE0102): cmap[0x6E6E],
        (0x6E6E, 0xE0104): uvs[0x6E6E, 0xE0101],
    }
    for r in rows("routes.tsv"):
        dest, k, method = group(r["keys"]), parse(r["source"]), r["route"]
        if wanted is not None and wanted.isdisjoint(dest):
            continue
        if method == "manual":
            label, glyph = custom.pop(k)
        elif method == "water" and k == (0x6E6E, 0xE0103):
            label, glyph = SEPARATED, separated(noto, "Serif")
        else:
            if method == "water":
                label = water.pop(k)
            elif method == "jp90":
                label = old[cmap[k[0]]]
            elif method in ("linked", "registered", "svs"):
                label = uvs[k]
            else:
                check(
                    method in ("jis", "body", "mapped") and len(k) == 1, "Unknown route"
                )
                label = cmap[k[0]]
            check(method == "water" or r["cid"] == label, f"Wrong CJK donor: {k}")
            if label in FITTED:
                glyph = fitted(noto, label)
                label = label + " / " + FITTED[label]
            else:
                glyph = to_tt(glyphs[label].draw)
        slot = plan.put(dest, glyph, method, label)
        dx, dy = int(r["dx"]), int(r["dy"])
        if dx or dy:
            check(dx * dx + dy * dy <= 103**2, "Excessive optical shift")
            plan.shifts[slot] = (dx, dy)
    if wanted is None:
        check(not custom and not water, "Unassigned IVS recipe")

    for char, parts in ADDITIONS.items():
        if wanted is not None and (ord(char),) not in wanted:
            continue
        plan.put(
            [(ord(char),)],
            assembled(assemble(noto, "Serif", char)),
            "custom",
            " + ".join(parts),
        )
    for method, pairs in (
        ("parts", inherited_pairs()),
        ("parts-005", read_recipes(HERE / "parts.tsv")),
    ):
        for cp, recipe in pairs.items():
            if wanted is not None and (cp,) not in wanted:
                continue
            halves = [cut(rings(glyphs[cmap[c]]), ids, x, y) for c, ids, x, y in recipe]
            label = " + ".join(
                f"{chr(c)} [{','.join(map(str, ids))}] ({x},{y})"
                for c, ids, x, y in recipe
            )
            plan.put([(cp,)], join(halves), method, label)
    for row in rows("fitted.tsv"):
        if wanted is not None and (ord(row["cp"]),) not in wanted:
            continue
        label, glyph = fit_component(noto, row)
        plan.put([(ord(row["cp"]),)], glyph, "parts-fit", label)


def latin_run(font, glyphs, run, policy):
    # Decompose in the source coordinate system before translating accents.
    recording = DecomposingRecordingPen(glyphs)
    advance = 0
    for name, dx, dy, x, y in run:
        check(name != ".notdef" and dy == 0, "Missing Latin donor")
        glyphs[name].draw(TransformPen(recording, (1, 0, 0, 1, advance + x, y)))
        advance += dx
    width = {"natural": advance, "half": 500, "em": 1000, "zero": 0}[policy]
    offset = (width - advance) / 2
    scale_x = 1
    if policy == "zero":
        # Use Noto's origin, including the tie bar that straddles two letters.
        check(len(run) == 1 and advance == 0, "Expected nonspacing mark")
    elif not advance:
        check(len(run) == 1 and width > 0, "Unanchored accent")
        source = font["glyf"][run[0][0]]
        offset = (width - source.xMin - source.xMax) / 2
    elif width < advance:
        scale_x, offset = width / advance, 0
    pen = TTGlyphPen(None)
    recording.replay(
        TransformPen(pen, (SCALE * scale_x, 0, 0, SCALE, offset * SCALE, 0))
    )
    return pen.glyph(dropImpliedOnCurves=True), round(width * SCALE)


def symbols(plan, noto, latin):
    cmap, glyphs = noto.getBestCmap(), noto.getGlyphSet()
    lm, alphabet = latin.getBestCmap(), latin.getGlyphSet()
    turns = feature(noto, "vert")
    for row in rows("symbols.tsv"):
        keys, cp = group(row["keys"]), int(row["cp"], 16)
        method, policy, v = row["route"], row["width"], row["vertical"]
        label = sequence((cp,))
        if method == "space":
            glyph, width = blank(latin, policy)
        elif method == "latin":
            label = lm[cp]
            advance = latin["hmtx"][label][0]
            glyph, width = latin_run(
                latin, alphabet, [(label, advance, 0, 0, 0)], policy
            )
        elif method == "compose":
            check(cp == 0x2252, "Expected ≒")
            dots = rings(glyphs[cmap[ord("∴")]])
            glyph = assembled(
                [
                    cut(rings(glyphs[cmap[ord("＝")]]), (0, 1), 0, 0),
                    cut(dots, (0,), -240, 0),
                    cut(dots, (2,), 0, 0),
                ]
            )
            width, label = EM, "＝ + ∴"
        else:
            check(method == "cjk", "Unknown symbol")
            label = cmap[cp]
            advance = noto["hmtx"][label][0]
            width = {"natural": advance, "half": 500, "em": 1000, "zero": 0}[policy]
            offset = (width - advance) / 2
            glyph = to_tt(
                lambda pen, name=label, x=offset: glyphs[name].draw(
                    TransformPen(pen, (1, 0, 0, 1, x, 0))
                )
            )
            width = round(width * SCALE)
        n = plan.put(keys, glyph, method, label, width=width)
        if policy == "zero":
            check(advance == 0, "Expected an unspaced accent")
            plan.donors["mark", label] = n
        elif (method == "cjk" and advance == 1000) or (
            method == "latin" and policy == "natural"
        ):
            plan.donors[method, label] = n
        if v in ("-", "rotate"):
            continue
        if v == "turn":
            # Rotate clockwise about (500, 380) in the y-up CJK em.
            vg = to_tt(
                lambda pen, name=label: glyphs[name].draw(
                    TransformPen(pen, (0, -1, 1, 0, 120, 880))
                )
            )
            vlabel = label + " clockwise"
        elif v == "upright":
            vg, vlabel = to_tt(glyphs[label].draw), label
        else:
            check(turns[label] == v, f"Unexpected vertical form: {label}")
            vg, vlabel = to_tt(glyphs[v].draw), v
        plan.vert[n] = plan.put((), vg, "vert", vlabel)
        plan.donors["cjk", vlabel] = plan.vert[n]
    plan.vert.update(rotations({k[0]: n for k, n in plan.keys.items() if len(k) == 1}))


def blank(latin, policy):
    width = {
        "natural": latin["hmtx"][latin.getBestCmap()[32]][0],
        "half": 500,
        "em": 1000,
    }[policy]
    return TTGlyphPen(None).glyph(), round(width * SCALE)


def combine(plan, pairs, noto, latin, folder):
    cjk = hb.Font(hb.Face((folder / CJK).read_bytes(), 0))
    western = hb.Font(hb.Face((folder / LATIN).read_bytes()))
    glyphs, alphabet = noto.getGlyphSet(), latin.getGlyphSet()
    check(not set(VOICED) & pairs.keys(), "Unexpected PUP for a voiced kana")
    for k, p in (pairs | dict.fromkeys(VOICED)).items():
        if k[0] in supplements.HENTAIGANA:
            plan.reserve([(p,)])
        elif k[0] < 0x3000:
            run = shape(western, latin.getGlyphOrder(), k, "ltr")
            glyph, width = latin_run(latin, alphabet, run, "natural")
            plan.put(
                [(p,)], glyph, "latin-mark", " + ".join(r[0] for r in run), width=width
            )
        else:
            a, b = [shape(cjk, noto.getGlyphOrder(), k, d) for d in ("ltr", "ttb")]
            check(
                len(a) == len(b) == 1
                and a[0][0] != b[0][0]
                and (a[0][1], b[0][2]) == (1000, -1000),
                "Bad kana substitution",
            )
            x, y = a[0][0], b[0][0]
            n = plan.put(
                [(p,)] if p is not None else (), to_tt(glyphs[x].draw), "kana", x
            )
            if p is None:
                plan.voiced[k] = n
            plan.vert[n] = plan.put((), to_tt(glyphs[y].draw), "vert", y)
            plan.donors["cjk", x] = n
            plan.donors["cjk", y] = plan.vert[n]
    for cp in HINTS:
        plan.put([(cp,)], TTGlyphPen(None).glyph(), "hint", "Apple Japanese")
    check(len(plan.vert) == 402, "Wrong vertical set")


def regional_rows():
    for row in rows("regional.tsv"):
        yield group(row["keys"]), parse(row["source"]), row


def regional_glyphs(plan, catalog, forms, direct, *, wanted=None):
    def recipes():
        for key, pieces in regional.recipes(rows("parts-006.tsv")):
            dest = group(key)
            if wanted is None or not wanted.isdisjoint(dest):
                yield dest, pieces

    for dest, method, label, glyph, (dx, dy) in regional.assignments(
        catalog, direct, recipes(), forms, partial=wanted is not None
    ):
        slot = plan.put(dest, glyph, method, label)
        if dx or dy:
            plan.shifts[slot] = (dx, dy)


def plans(noto, latin, folder, pairs):
    mj, gj = Plan(), Plan()
    for f in (mj, gj):
        f.put(
            (), to_tt(noto.getGlyphSet()[".notdef"].draw), "notdef", "Noto Serif CJK JP"
        )
    ideographs(mj, noto)
    with regional.catalog(noto, folder / CJK) as catalog:
        forms = regional.collect(regional.drawings(noto, catalog), mj.drawings)
        regional_glyphs(mj, catalog, forms, regional_rows())
    symbols(mj, noto, latin)
    combine(mj, pairs, noto, latin, folder)
    for cp in supplements.HENTAIGANA:
        mj.reserve([(cp,)])
    space, width = blank(latin, "natural")
    gj.put([(32,), (160,)], space, "space", "U+0020", width=width)
    with TTFont(folder / supplements.ADMIN, lazy=True) as admin:
        for cp in sorted(supplements.identities(admin)):
            gj.reserve([(cp,)])
    base = SimpleNamespace(style="Serif", mj=mj.tables(), gj=gj.tables(), pairs=pairs)
    supplements.hentaigana(base, mj.keys, mj.origins, folder)
    gj.origins.update(supplements.administrative(base, gj.keys, folder))
    return mj, gj


@contextmanager
def inputs(folder):
    for name in EXTRA:
        check(
            sha(folder / name) == supplements.DIGESTS[name],
            f"Wrong supplemental input {name}",
        )
    check(sha(folder / LATIN) == LATIN_SHA, f"Unexpected {LATIN}")
    with original(folder, "Serif") as noto, TTFont(folder / LATIN, lazy=True) as latin:
        check(latin["head"].unitsPerEm == 1000, "Expected 1000-em Noto Serif")
        yield noto, latin
