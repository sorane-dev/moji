"""Append non-Hangul, non-ideographic Noto Serif inputs to the MJ face.

Keep the existing Japanese aliases and glyph order fixed. No Hangul face
or additional character set is required to support the IPAmj inputs.
"""

from __future__ import annotations

from fontTools import unicodedata as ud
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from noto_parts import check

from ..repertoire import aliases, mapping
from ..static import EM, SCALE, to_tt
from .sources import feature


def ideograph(cp):
    # Keep radicals and symbols even where CJK uses the same outline as
    # a unified ideograph. Only their non-ideographic inputs are added.
    return ud.block(chr(cp)).startswith(
        ("CJK Unified Ideographs", "CJK Compatibility Ideographs")
    )


def latin_glyph(font, glyphs, name, width=None):
    """Flatten the TrueType components before the em change and width fit."""

    recording = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(recording)
    advance = font["hmtx"][name][0]
    if width is None:
        width = advance
    sx = min(1, width / advance) if advance else 1
    dx = (width - sx * advance) / 2
    pen = TTGlyphPen(None)
    recording.replay(TransformPen(pen, (SCALE * sx, 0, 0, SCALE, SCALE * dx, 0)))
    return pen.glyph(dropImpliedOnCurves=True), round(width * SCALE)


def western(plan, font):
    """Keep every original Noto Serif slot, even for shared punctuation.

    Word processors can use the extra lowercase capitals and figures via
    GSUB. The original, proportional forms of half-width defaults remain
    available as separate slots. Legacy spacing / accent aliases stay intact.
    """

    letters = font.getGlyphSet()
    keys = aliases(mapping(font))
    for n in font.getGlyphOrder():
        routes = keys.get(n, [])
        slot = plan.donors.get(("latin", n), plan.donors.get(("mark", n)))
        if slot is not None:
            check(
                all(plan.keys[k] == slot for k in routes), "Changed Noto Serif aliases"
            )
        else:
            add = [k for k in routes if k not in plan.keys]
            glyph, width = latin_glyph(font, letters, n)
            slot = plan.put(add, glyph, "extra-latin", n, width=width)
            if not add:
                plan.purposes[slot] = "Noto Serif original"
            kind = (
                "mark"
                if any(ud.category(chr(k[0])).startswith("M") for k in routes)
                else "latin"
            )
            plan.donors[kind, n] = slot
        plan.western[n] = slot
    check(
        len(set(plan.western.values())) == len(font.getGlyphOrder()) == 3256,
        "Latin glyph inventory",
    )


def punctuation(plan, noto):
    """Extend the main face without disturbing the existing glyph order."""

    glyphs = noto.getGlyphSet()
    codes = mapping(noto)
    turns = feature(noto, "vert")
    added = {}
    for key, cid in sorted(codes.items()):
        c = key[0]
        if key in plan.keys or ideograph(c) or ud.script(chr(c)) == "Hang":
            continue
        if len(key) == 2 and codes[c,] == cid:
            plan.keys[key] = plan.keys[c,]
        else:
            added[key] = cid
    for cid, keys in aliases(added).items():
        width = round(noto["hmtx"][cid][0] * SCALE)
        name = plan.put(keys, to_tt(glyphs[cid].draw), "extra-cjk", cid, width=width)
        plan.vertical[name] = (
            round(noto["vmtx"][cid][0] * SCALE),
            round(noto["VORG"][cid] * SCALE) - plan.glyphs[name].yMax,
        )
        if width == EM:
            plan.donors.setdefault(("cjk", cid), name)
        if other := turns.get(cid):
            plan.vert[name] = plan.put(
                (), to_tt(glyphs[other].draw), "extra-vertical", other
            )
    check(len(added) > 1100, "Missing punctuation")


def extend(plan, noto, latin):
    """Append all non-Hangul inputs to a fully ordered, unshifted MJ plan."""
    from .widths import variants

    old = set(plan.keys)
    western(plan, latin)
    punctuation(plan, noto)
    variants(plan, noto, latin)
    extra = plan.keys.keys() - old
    check(
        len(extra) == 3430 and sum(len(k) == 2 for k in extra) == 16,
        "Unexpected MJ additions",
    )
    check(len(plan.glyphs) <= 65535, "MJ face exceeds 16-bit GID space")
