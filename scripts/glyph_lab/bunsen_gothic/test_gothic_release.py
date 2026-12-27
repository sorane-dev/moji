"""Regression tests for promotion, release names and editable motion data."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables.TupleVariation import TupleVariation

if __package__:
    from . import gothic_release as release
else:
    import gothic_release as release


def font():
    f = TTFont()
    f.setGlyphOrder([".notdef", "space", "mj000001"])
    f["maxp"] = newTable("maxp")
    f["maxp"].numGlyphs = 3
    f["name"] = newTable("name")
    for i, s in {
        1: "Bunsen Gothic GJ Face",
        3: "0.20.0;MOJI;old",
        5: "Version 0.22.0",
        6: "old",
        13: "terms",
        25: "BunsenKAGEGothicGJFace",
        257: "Light",
        258: "BunsenKAGEGothicGJFace-Light",
    }.items():
        f["name"].setName(s, i, 3, 1, 1033)
    f["name"].setName("文選ゴシック GJ面", 1, 3, 1, 1041)
    f["name"].setName("IPAmjMincho Version 006.01", 3, 1, 0, 0)
    f["fvar"] = newTable("fvar")
    f["fvar"].instances = [SimpleNamespace(postscriptNameID=258, subfamilyNameID=257)]
    f["glyf"] = newTable("glyf")
    f["glyf"].glyphs = {}
    f["glyf"].glyphOrder = f.getGlyphOrder()
    f["gvar"] = newTable("gvar")
    f["gvar"].variations = {}
    for k in ("hmtx", "vmtx"):
        f[k] = newTable(k)
        f[k].metrics = {}
    for n in f.getGlyphOrder():
        p = TTGlyphPen(None)
        if n != "space":
            p.moveTo((4, -5))
            p.lineTo((4, 25))
            p.qCurveTo((30, 40), (45, 25))
            p.lineTo((45, -5))
            p.closePath()
        f["glyf"][n] = p.glyph()
        f["glyf"][n].recalcBounds(None)
        f["hmtx"][n] = (101, 4)
        f["vmtx"][n] = (87, 32)
        f["gvar"].variations[n] = (
            []
            if n == "space"
            else [
                TupleVariation(
                    {"wght": (0, 1, 1)},
                    [(2, -1), None, (0, 3), None, (4, 2), (0, 0), (1, 0), None, None],
                )
            ]
        )
    return f


class ReleaseTest(unittest.TestCase):
    def test_names_cover_both_platforms_and_named_instances(self):
        f = font()
        before = f["name"].compile(f)
        names = release.official_names(f, 1)
        self.assertEqual(before, f["name"].compile(f))
        self.assertEqual(names.getName(1, 3, 1, 1041).toUnicode(), "文選ゴシック GJ面")
        self.assertEqual(names.getDebugName(13), "terms")
        self.assertEqual(
            names.getName(3, 1, 0, 0).toUnicode(),
            f"{release.VERSION};MOJI;BunsenGothicGJ-Regular",
        )
        self.assertEqual(names.getDebugName(5), f"Version {release.VERSION}")
        self.assertEqual(names.getDebugName(25), "BunsenGothicGJ")
        self.assertEqual(names.getDebugName(258), "BunsenGothicGJ-Light")
        f["name"].removeNames(nameID=25)
        f["fvar"].instances[0].postscriptNameID = 65535
        self.assertEqual(release.official_names(f, 0).getDebugName(25), "BunsenGothic")

    def test_round_trip_sparse_deltas_and_phantom_points(self):
        for gid, n in ((0, ".notdef"), (2, "mj000001")):
            a, b = font(), font()
            row = release.glyph_record(gid, n, a)
            b["glyf"].glyphs.pop(n)
            b["gvar"].variations[n] = []
            release.restore_glyph(b, json.loads(json.dumps(row)))
            self.assertEqual(release.glyph_record(gid, n, b), row)
            self.assertTrue(release.data_equal(a, b, n))
            b["gvar"].variations[n][0].coordinates[-1] = (0, 0)
            self.assertFalse(release.data_equal(a, b, n))

    def test_empty_glyph_and_motion_only_change(self):
        a, b = font(), font()
        self.assertTrue(release.data_equal(a, b, "space"))
        b["vmtx"]["space"] = (87, 33)
        self.assertFalse(release.data_equal(a, b, "space"))
        b["gvar"].variations["mj000001"][0].axes["wght"] = (-1, -1, 0)
        self.assertFalse(release.data_equal(a, b, "mj000001"))

    def test_incomplete_glyph_record_is_rejected(self):
        f = font()
        for field, invalid in (
            ("gid", 1),
            ("contours", []),
            ("contours", [[[1, 1, 1]]]),
            ("deltas", [[[0, 1, 1], [[0, 1]]]]),
        ):
            row = release.glyph_record(2, "mj000001", f)
            with self.assertRaises(ValueError):
                release.restore_glyph(f, {**row, field: invalid})

    def test_partial_or_stale_review_must_not_promote(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "font"
            report = Path(folder) / "review"
            p.write_bytes(b"one")
            review = {
                "sha256": release.digest(p),
                "bytes": 3,
                "base": release.BASE_HASH,
                "geometry_checked": False,
            }
            release.save(report, review)
            with self.assertRaisesRegex(ValueError, "Full sweep"):
                release.check_proof(p, report)
            p.write_bytes(b"two")
            with self.assertRaisesRegex(ValueError, "Unrelated"):
                release.check_proof(p, report)
