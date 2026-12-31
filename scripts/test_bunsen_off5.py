"""Unit and integration tests for OFF 5th Edition merge & packaging scripts."""

from __future__ import annotations

import array
import importlib.util
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "scripts" / "glyph_lab"
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))

import bunsen_off5_merge as off5  # noqa: E402
import package_off5 as pkg  # noqa: E402

HAS_BEYOND64K = importlib.util.find_spec("fontTools.ttLib.beyond64k") is not None


class TestOff5Helpers(unittest.TestCase):
    def test_validate_family_names(self):
        off5.validate_family_names("Bunsen KAGE Mincho OFF5", "文選KAGE明朝 OFF5")
        for en, ja in (
            ("IPA OFF5", "文選KAGE明朝 OFF5"),
            ("Bunsen OFF5", "IPAmj OFF5"),
            ("acgjm OFF5", "文選 OFF5"),
            ("", "文選 OFF5"),
        ):
            with self.subTest(en=en, ja=ja):
                with self.assertRaises(ValueError):
                    off5.validate_family_names(en, ja)

    def test_remap_sources_tsv(self):
        raw = (
            "face\tgid\tsequences\tvertical_for_gid\tgj_name\tsource\tkey_or_gid\n"
            "MJ\t0\t\t\t\t.notdef\t\n"
            "MJ\t2\tU+3001\t\t\tsrc\t2\n"
            "MJ\t3\t\t2\t\tsrc\t3\n"
            "GJ\t0\t\t\t\t.notdef\t\n"
            "GJ\t1\tU+0020 | U+00A0\t\t\tspace\t\n"
            "GJ\t2\tU+100000\t\tGJ000001\tacgjm\t2\n"
            "EX\t0\t\t\t\t.notdef\t\n"
            "EX\t1\tU+30000\t\t\tnoto\t1\n"
        ).encode("utf-8")
        gid_map = {
            "face_gid_map": {
                "MJ": {"0": 0, "1": 1, "2": 2, "3": 3},
                "GJ": {"2": 4},
                "EX": {"1": 5},
            },
            "dedup_refs": [{"face": "EX", "orig_gid": 1, "new_gid": 5, "target_gid": 2}],
        }
        out, stats = pkg.remap_sources_tsv(raw, gid_map)
        self.assertEqual(stats, {"kept": 5, "dropped": 3, "deduped": 1})
        lines = out.decode("utf-8").splitlines()
        self.assertTrue(lines[0].endswith("\torig_gid\tdedup_target_gid"))
        self.assertIn("GJ\t4\tU+100000\t\tGJ000001\tacgjm\t2\t2\t", lines)
        self.assertIn("EX\t5\tU+30000\t\t\tnoto\t1\t1\t2", lines)


@unittest.skipUnless(HAS_BEYOND64K, "fontTools >= 4.69 with beyond64k required")
class TestOff5MergeIntegration(unittest.TestCase):
    def _make_rect_glyph(self, x0: int, y0: int, x1: int, y1: int):
        from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
        from fontTools.ttLib.tables.ttProgram import Program

        gl = Glyph()
        gl.numberOfContours = 1
        gl.coordinates = GlyphCoordinates([(x0, y0), (x0, y1), (x1, y1), (x1, y0)])
        gl.flags = array.array("B", [1, 1, 1, 1])
        gl.endPtsOfContours = [3]
        gl.program = Program()
        return gl

    def _build_face(self, path: Path, family_en: str, glyphs: dict, cmap: dict, *, uvs: dict | None = None, gsub_feats: dict | None = None, is_duo: bool = False):
        from fontTools.fontBuilder import FontBuilder
        from fontTools.ttLib import newTable
        from fontTools.ttLib.tables import otTables
        from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
        from fontTools.ttLib.tables.TupleVariation import TupleVariation

        order = list(glyphs.keys())
        fb = FontBuilder(1000, isTTF=True)
        fb.setupGlyphOrder(order)
        fb.setupCharacterMap(cmap)
        # Ensure cmap Format 12 subtable exists even for small BMP-only fixtures.
        if not any(t.format == 12 for t in fb.font["cmap"].tables):
            sub12 = CmapSubtable.newSubtable(12)
            sub12.platformID = 3
            sub12.platEncID = 10
            sub12.language = 0
            sub12.cmap = dict(cmap)
            fb.font["cmap"].tables.append(sub12)
        fb.setupGlyf(glyphs)
        fb.setupHorizontalMetrics({g: (1000, 0) for g in order})
        fb.setupHorizontalHeader(ascent=800, descent=-200, lineGap=0)
        fb.setupVerticalMetrics({g: (1000, 0) for g in order})
        fb.setupVerticalHeader(ascent=500, descent=-500, lineGap=0)
        lic = "IPA Font License Agreement v1.0" if is_duo else "SIL Open Font License 1.1"
        fb.setupNameTable(
            {
                "familyName": family_en,
                "styleName": "Regular",
                "uniqueFontIdentifier": f"TEST:{family_en}",
                "fullName": f"{family_en} Regular",
                "version": "Version 0.1.0",
                "psName": family_en.replace(" ", "") + "-Regular",
                "licenseDescription": lic,
            }
        )
        fb.font["name"].setName(family_en, 1, 3, 1, 0x411)
        fb.setupOS2()
        fb.setupPost(keepGlyphNames=False)
        fb.font["post"].formatType = 3.0
        fb.setupFvar(
            [("wght", 300.0, 400.0, 700.0, "Weight")],
            [
                {"location": {"wght": 300.0}, "stylename": "Light"},
                {"location": {"wght": 400.0}, "stylename": "Regular"},
                {"location": {"wght": 700.0}, "stylename": "Bold"},
            ],
        )
        avar = newTable("avar")
        avar.segments = {"wght": {-1.0: -1.0, 0.0: 0.0, 1.0: 1.0}}
        fb.font["avar"] = avar

        gvar = newTable("gvar")
        gvar.version = 1
        gvar.reserved = 0
        gvar.variations = {}
        for gn, gl in glyphs.items():
            if gl.numberOfContours > 0:
                n = len(gl.coordinates)
                deltas = [(5, 5)] * n + [(0, 0)] * 4
                gvar.variations[gn] = [TupleVariation({"wght": (0.0, 1.0, 1.0)}, deltas)]
            else:
                gvar.variations[gn] = []
        fb.font["gvar"] = gvar

        if uvs is not None:
            sub14 = CmapSubtable.newSubtable(14)
            sub14.platformID = 0
            sub14.platEncID = 5
            sub14.language = 0
            sub14.cmap = {}
            sub14.uvsDict = uvs
            fb.font["cmap"].tables.append(sub14)

        if gsub_feats:
            # Build simple SingleSubst lookups
            gsub = newTable("GSUB")
            tbl = otTables.GSUB()
            tbl.Version = 0x00010000
            tbl.ScriptList = otTables.ScriptList()
            sr = otTables.ScriptRecord()
            sr.ScriptTag = "DFLT"
            sr.Script = otTables.Script()
            sr.Script.DefaultLangSys = otTables.LangSys()
            sr.Script.DefaultLangSys.ReqFeatureIndex = 0xFFFF
            sr.Script.DefaultLangSys.FeatureIndex = list(range(len(gsub_feats)))
            sr.Script.LangSysRecord = []
            tbl.ScriptList.ScriptRecord = [sr]

            tbl.FeatureList = otTables.FeatureList()
            tbl.FeatureList.FeatureRecord = []
            tbl.LookupList = otTables.LookupList()
            tbl.LookupList.Lookup = []
            for idx, (tag, mapping) in enumerate(sorted(gsub_feats.items())):
                fr = otTables.FeatureRecord()
                fr.FeatureTag = tag
                fr.Feature = otTables.Feature()
                fr.Feature.LookupListIndex = [idx]
                tbl.FeatureList.FeatureRecord.append(fr)

                lk = otTables.Lookup()
                lk.LookupType = 1
                lk.LookupFlag = 0
                st = otTables.SingleSubst()
                st.mapping = dict(mapping)
                lk.SubTable = [st]
                tbl.LookupList.Lookup.append(lk)
            gsub.table = tbl
            fb.font["GSUB"] = gsub

        fb.font.save(path)

    def _build_synthetic_otc(self, d: Path, *, is_duo: bool = False) -> Path:
        from fontTools.ttLib import TTCollection, TTFont

        mj_p, gj_p, ex_p, otc_p = d / "mj.ttf", d / "gj.ttf", d / "ex.ttf", d / "test.otc"
        self._build_face(
            mj_p,
            "Bunsen Mincho" if is_duo else "Bunsen KAGE Mincho",
            {
                ".notdef": self._make_rect_glyph(0, 0, 50, 50),
                "space": self._make_rect_glyph(0, 0, 0, 0),
                "uni6C38": self._make_rect_glyph(100, 100, 600, 600),
                "uni6C38.ivs": self._make_rect_glyph(120, 120, 580, 580),
                "uni5026": self._make_rect_glyph(50, 50, 500, 500),
                "uni5026.jp90": self._make_rect_glyph(60, 60, 490, 490),
                "uni3001": self._make_rect_glyph(80, 80, 300, 300),
                "uni3001.vert": self._make_rect_glyph(90, 90, 310, 310),
            },
            {0x0020: "space", 0x6C38: "uni6C38", 0x5026: "uni5026", 0x3001: "uni3001"},
            uvs={0xE0100: [(0x6C38, "uni6C38.ivs")]},
            gsub_feats={
                "jp90": {"uni5026": "uni5026.jp90"},
                "vert": {"uni3001": "uni3001.vert"},
            },
            is_duo=is_duo,
        )
        self._build_face(
            gj_p,
            "Bunsen KAGE Mincho GJ Face",
            {
                ".notdef": self._make_rect_glyph(0, 0, 50, 50),
                "space": self._make_rect_glyph(0, 0, 0, 0),
                "u100000": self._make_rect_glyph(200, 200, 700, 700),
            },
            {0x0020: "space", 0x100000: "u100000"},
        )
        # EX includes one exact duplicate of MJ uni6C38 (tests cross-face dedup) + one EX vert
        self._build_face(
            ex_p,
            "Bunsen KAGE Mincho EX Face",
            {
                ".notdef": self._make_rect_glyph(0, 0, 50, 50),
                "u30000": self._make_rect_glyph(100, 100, 600, 600),
                "u301E": self._make_rect_glyph(10, 10, 200, 200),
                "u301E.vert": self._make_rect_glyph(20, 20, 210, 210),
            },
            {0x30000: "u30000", 0x301E: "u301E"},
            uvs={0xFE00: [(0x30000, "u30000")]},
            gsub_feats={"vert": {"u301E": "u301E.vert"}},
        )
        tc = TTCollection()
        tc.fonts = [TTFont(mj_p), TTFont(gj_p), TTFont(ex_p)]
        tc.save(otc_p)
        return otc_p

    def test_merge_off5_dedup_and_duo_guard(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            otc = self._build_synthetic_otc(d, is_duo=False)
            out = d / "merged-off5.ttf"
            gmap = d / "gid-map.json"
            rep = off5.build_off5_font(
                otc, out, dedup_cross_face=True, allow_under_64k=True, gid_map_out=gmap
            )
            self.assertIn(12, rep["cmap_formats"])
            self.assertTrue(14 in rep["cmap_formats"] or 15 in rep["cmap_formats"])
            self.assertEqual(rep["gsub_features"], ["jp90", "vert"])
            self.assertEqual(rep["gsub_merged"], {"EX": {"vert": 1}})
            self.assertEqual(rep["faces"]["EX"]["dedup_applied"], 1)
            self.assertIn("GLYF", rep["table_sizes"])
            self.assertIn("GVAR", rep["table_sizes"])
            self.assertIn("MAXP", rep["table_sizes"])
            self.assertTrue(gmap.exists())

            duo_otc = self._build_synthetic_otc(d, is_duo=True)
            with self.assertRaises(ValueError):
                off5.build_off5_font(duo_otc, d / "duo.ttf", allow_under_64k=True)

    def test_retrofit_protects_template_composites_and_vertical_vmtx(self):
        import json
        from fontTools.ttLib import TTFont
        from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
        import bunsen_off5_hybrid as hyb

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            otc = self._build_synthetic_otc(d, is_duo=False)
            base_ttf = d / "base.ttf"
            off5.build_off5_font(otc, base_ttf, dedup_cross_face=True, allow_under_64k=True)

            # Inject a composite glyph referencing uni5026 (child) into base_ttf.
            tt = TTFont(base_ttf)
            go = tt.getGlyphOrder()
            child_gn = "uni5026"
            child_gid = go.index(child_gn)
            child_gl = tt["GLYF"][child_gn]
            child_gl.recalcBounds(tt["GLYF"])
            child_orig_ymax = int(child_gl.yMax)
            comp_gl = Glyph()
            comp_gl.numberOfContours = -1
            c = GlyphComponent()
            c.glyphName = child_gn
            c.x = 0
            c.y = 0
            c.flags = 0x0002 | 0x0004
            comp_gl.components = [c]
            tt["GLYF"].glyphs["uni3001"] = comp_gl
            tt["GVAR"].variations["uni3001"] = []
            # Also pick a non-composite target (uni6C38.ivs -> first glyph not protected)
            # (note: uni6C38 itself is legitimately protected because EX u30000 dedups to it).
            varc_gn = next(g for g in go if g not in (".notdef", "space", "uni5026", "uni6C38", "uni3001"))
            varc_gid = go.index(varc_gn)
            vgl = tt["GLYF"][varc_gn]
            vgl.recalcBounds(tt["GLYF"])
            varc_orig_ymax = int(vgl.yMax)
            varc_orig_tsb = tt["VMTX"][varc_gn][1]
            tt.save(base_ttf)

            exp = d / "exp"
            exp.mkdir()
            (exp / "stats.json").write_text(json.dumps({"mode": "Hybrid"}), encoding="utf-8")
            part_ctr = [{"p": [0, 0, 100, 0, 100, 100, 0, 100], "f": [1, 1, 1, 1]}]
            (exp / "parts.jsonl").write_text(
                json.dumps({"gn": "vp00000", "uses": 2, "m": [part_ctr] * 11}) + "\n",
                encoding="utf-8",
            )
            (exp / "glyphs.jsonl").write_text(
                json.dumps({"gid": child_gid, "k": "varc", "refs": [{"gn": "vp00000", "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}]}) + "\n"
                + json.dumps({"gid": go.index("uni6C38"), "k": "varc", "refs": [{"gn": "vp00000", "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}]}) + "\n"
                + json.dumps({"gid": varc_gid, "k": "varc", "refs": [{"gn": "vp00000", "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}]}) + "\n",
                encoding="utf-8",
            )

            out_ttf = d / "out.ttf"
            rep = hyb.assemble_retrofit(base_ttf, exp, out_ttf, iup_tol=6.0, two_weight=True)
            self.assertEqual(rep["skipped_protected_composites"], 2)
            self.assertEqual(rep["replaced_varc"], 1)
            out_tt = TTFont(out_ttf)
            self.assertIn(varc_gn, out_tt["VARC"].table.Coverage.glyphs)
            self.assertNotIn(child_gn, out_tt["VARC"].table.Coverage.glyphs)
            self.assertNotIn("uni6C38", out_tt["VARC"].table.Coverage.glyphs)
            self.assertEqual(out_tt["VMTX"][varc_gn][1], varc_orig_tsb + varc_orig_ymax)
            self.assertGreater(child_orig_ymax, 0)

    def test_native_off5_varc_build_and_roundtrip(self):
        import json
        from fontTools.ttLib import TTFont
        import bunsen_off5_hybrid as hyb

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            exp = d / "native_exp"
            exp.mkdir()
            (exp / "manifest.json").write_text(
                json.dumps(
                    {
                        "upem": 4096,
                        "ascender": 3605,
                        "descent": -491,
                        "style": "Mincho",
                        "family_en": "Native Test OFF5",
                        "family_ja": "試験OFF5",
                        "glyphs": [
                            {"gid": 2, "gn": "u4E00", "cp": 0x4E00},
                            {"gid": 3, "gn": "u4E01", "cp": 0x4E01},
                            {"gid": 4, "gn": "u4E01.vE0100", "cp": 0x4E01, "vs": 0xE0100},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (exp / "stats.json").write_text(json.dumps({"mode": "Hybrid"}), encoding="utf-8")
            # Simple cubic contour (flag 0x80 = cubic off-curve)
            c400 = [{"p": [100, 100, 100, 600, 400, 900, 900, 900, 900, 100], "f": [1, 128, 128, 1, 1]}]
            c700 = [{"p": [80, 80, 80, 620, 400, 920, 920, 920, 920, 80], "f": [1, 128, 128, 1, 1]}]
            ms_part = [c400, c400, c400, c700, c400, c400, c400, c400, c400, c700, c400]
            (exp / "parts.jsonl").write_text(
                json.dumps({"gn": "vp00000", "uses": 2, "m": ms_part}) + "\n",
                encoding="utf-8",
            )
            (exp / "glyphs.jsonl").write_text(
                json.dumps({"gid": 2, "k": "varc", "refs": [{"gn": "vp00000", "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}]}) + "\n"
                + json.dumps({"gid": 3, "k": "flat", "m": [c400, c400, c400, c700]}) + "\n"
                + json.dumps({"gid": 4, "k": "varc", "refs": [{"gn": "vp00000", "tx": 50, "ty": -50, "cw": 0.0, "ch": 0.0, "d": 0.5}]}) + "\n",
                encoding="utf-8",
            )

            out_ttf = d / "native.ttf"
            rep = hyb.assemble_native(exp, out_ttf, iup_tol=6.0, two_weight=True)
            self.assertEqual(rep["mode_pipeline"], "native")
            self.assertEqual(rep["parts_added"], 1)
            self.assertEqual(rep["varc_glyphs"], 2)
            self.assertEqual(rep["flat_glyphs"], 1)

            tt = TTFont(out_ttf)
            for tag in ("GLYF", "GVAR", "VARC", "HMTX", "VMTX", "MAXP", "fvar", "avar", "STAT"):
                self.assertIn(tag, tt)
            self.assertEqual([a.axisTag for a in tt["fvar"].axes], ["wght", "CWDT", "CHGT", "DENS"])
            g2_gn = tt.getGlyphOrder()[2]
            self.assertEqual(tt["VMTX"][g2_gn][1], 3605)
            self.assertIn(0x4E00, tt.getBestCmap())
            fmts = {t.format for t in tt["cmap"].tables}
            self.assertIn(12, fmts)
            self.assertTrue(14 in fmts or 15 in fmts)


if __name__ == "__main__":
    unittest.main()
