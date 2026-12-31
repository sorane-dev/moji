"""Check the saved collection against the proof manifest and the unedited font."""

from __future__ import annotations

from copy import copy
from itertools import pairwise

from fontTools.ttLib import TTFont

from bunsen_gothic.proof_metrics import verify_geometry
from noto_parts import check, sha

from ..plates import STUDY, tsv
from ..static import EM, ORIGIN
from .build import FILENAME, protected

FONT_SHA = "8ebebf41f2e2202c826a41e35728ea3434dcb80f678b33578e9fc1307d83920f"
LEDGER_SHA = "a32208e50482f8b6dfb3e05047763ca77a8011114f0f8b9d4345d852e8b48293"


def glyph_bytes(font):
    glyf = memoryview(font.reader["glyf"])
    for a, b in pairwise(font["loca"].locations):
        yield glyf[a:b]


def verify_right_edge(before, after):
    """A redrawn overhang can bring the rightmost outline back inside the em."""
    old = before["hhea"]
    derived = copy(old)
    derived.recalc(after)
    check(
        derived.advanceWidthMax == old.advanceWidthMax
        and derived.minLeftSideBearing == old.minLeftSideBearing
        and vars(derived) == vars(after["hhea"]),
        "Unexpected hhea change",
    )
    check(
        after["head"].xMax
        == max(g.xMax for g in after["glyf"].glyphs.values() if g.numberOfContours),
        "Incorrect rightmost bound",
    )


def verify_face(a, b, expected):
    tags = set(a.reader.keys())
    check(tags == set(b.reader.keys()), "Changed table list")
    for tag in tags - {"head", "name", "hmtx", "vmtx", "loca", "glyf"}:
        if tag == "hhea" and expected and a.reader[tag] != b.reader[tag]:
            verify_right_edge(a, b)
        else:
            check(a.reader[tag] == b.reader[tag], f"Changed {tag} table")
    order = a.getGlyphOrder()
    check(order == b.getGlyphOrder(), "Changed glyph order")
    check(not protected(a).intersection(expected), "Edited a component")
    edited = {
        i
        for i, (u, v) in enumerate(zip(glyph_bytes(a), glyph_bytes(b), strict=True))
        if u != v
    }
    check(edited == expected, "Undocumented or missing glyph change")
    for gid, name in enumerate(order):
        if gid in edited:
            glyph = b["glyf"][name]
            verify_geometry(glyph)
            check(
                b["hmtx"][name] == (EM, glyph.xMin)
                and b["vmtx"][name] == (EM, ORIGIN - glyph.yMax),
                f"Bad metrics for {name}",
            )
        else:
            check(
                all(a[t][name] == b[t][name] for t in ("hmtx", "vmtx")),
                f"Unexpected metric change for {name}",
            )


def verify(folder, out):
    before, after = folder / FILENAME, out / FILENAME
    ledger = out / "DATA/sweeps.tsv"
    check(sha(before) == STUDY["Sans"], "Wrong 0.004 input")
    check(sha(ledger) == LEDGER_SHA, "Changes differ from reviewed manifest")
    check(sha(after) == FONT_SHA, "Unexpected 0.005 output")
    changes = {}
    for row in tsv(ledger):
        key = row["face"], int(row["gid"])
        check(key not in changes, "Duplicate correction")
        changes[key] = row
    for i, face in enumerate(("MJ", "GJ")):
        opts = {"fontNumber": i, "lazy": True, "checkChecksums": 2}
        with TTFont(before, **opts) as a, TTFont(after, **opts) as b:
            verify_face(a, b, {gid for f, gid in changes if f == face})
    return changes
