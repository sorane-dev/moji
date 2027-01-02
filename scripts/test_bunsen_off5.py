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

    def test_package_native_zip_contents(self):
        import hashlib
        import json
        from zipfile import ZipFile

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            ttf = d / "dummy-step3.ttf"
            ttf.write_bytes(b"FAKE-OFF5-TTF-DATA")
            gw_lic = d / "GLYPHWIKI-LICENSE.txt"
            gw_lic.write_text("Copyright 2009 GlyphWiki Project.\n", encoding="utf-8")
            uni_lic = d / "UNICODE-LICENSE-V3.txt"
            uni_lic.write_text("UNICODE LICENSE V3\n", encoding="utf-8")
            qa_json = d / "qa.json"
            qa_json.write_text(
                json.dumps(
                    {
                        "broken_glyf_varc_composites": 0,
                        "blank_cmap_glyphs": 2,
                        "lower_roundtrip": {"400": {"h_match": True, "v_match": True, "verify_ok": True}},
                        "pango_png_bytes": 1234,
                        "pango_pdf_bytes": 567,
                    }
                ),
                encoding="utf-8",
            )
            verify_json = d / "verify.json"
            verify_json.write_text(
                json.dumps(
                    {
                        "num_glyphs": 100,
                        "cmap_mappings": 90,
                        "ivs_mappings": 10,
                        "outline_draw_errors": 0,
                        "hinted_draw_errors": 0,
                        "non_finite_coords": 0,
                        "variable": {"sampled_draw_errors": 0},
                    }
                ),
                encoding="utf-8",
            )
            build_json = d / "build.json"
            build_json.write_text(
                json.dumps(
                    {
                        "total_glyphs": 100,
                        "varc_glyphs": 80,
                        "parts_added": 10,
                        "flat_glyphs": 10,
                        "cmap12_count": 90,
                        "uvs_count": 10,
                        "gsub_features": 2,
                        "gpos_features": 7,
                        "iup_tol": 6.0,
                        "export_stats": {"partial_varc_glyphs": 30},
                    }
                ),
                encoding="utf-8",
            )
            out_zip = d / "BunsenKAGEMincho-OFF5-Native-v0.14.0.zip"
            res = pkg.package_native(
                ttf,
                out_zip,
                ttf_name="BunsenKAGEMincho-OFF5-Native-VF.ttf",
                style="mincho",
                version_tag="v0.14.0",
                glyphwiki_license=gw_lic,
                unicode_license=uni_lic,
                qa_json_path=qa_json,
                verify_json_path=verify_json,
                build_report_path=build_json,
                commit_sha="b8dd2bd",
            )
            self.assertEqual(res["ttf_name"], "BunsenKAGEMincho-OFF5-Native-VF.ttf")
            self.assertEqual(res["ttf_bytes"], len(b"FAKE-OFF5-TTF-DATA"))
            with ZipFile(out_zip, "r") as z:
                root = out_zip.stem + "/"
                names = set(z.namelist())
                for req in (
                    f"{root}BunsenKAGEMincho-OFF5-Native-VF.ttf",
                    f"{root}OFL.txt",
                    f"{root}NOTICE.txt",
                    f"{root}CODE/LICENSE",
                    f"{root}CODE/LICENSE-MIT",
                    f"{root}CODE/LICENSE-APACHE",
                    f"{root}LICENSES/GLYPHWIKI-LICENSE.txt",
                    f"{root}LICENSES/UNICODE-LICENSE-V3.txt",
                    f"{root}DATA/jisx0213-default-overrides.json",
                    f"{root}DATA/backward-compat-pup.json",
                    f"{root}DATA/public-kage-patches.json",
                    f"{root}DATA/part-substitution-profiles.json",
                    f"{root}QA/native-qa.json",
                    f"{root}QA/verify-font.json",
                    f"{root}QA/build-report.json",
                    f"{root}bunsen_off5_lower.py",
                    f"{root}README.txt",
                    f"{root}SHA256SUMS.txt",
                ):
                    self.assertIn(req, names, f"missing {req}")
                notice = z.read(f"{root}NOTICE.txt").decode("utf-8")
                self.assertIn("SIL Open Font License, Version 1.1", notice)
                self.assertIn("outline geometry is copied into this native build", notice)
                sums_txt = z.read(f"{root}SHA256SUMS.txt").decode("utf-8")
                for line in sums_txt.splitlines():
                    expected_sha, rel = line.split("  ", 1)
                    actual_sha = hashlib.sha256(z.read(f"{root}{rel}")).hexdigest()
                    self.assertEqual(actual_sha, expected_sha, f"SHA mismatch for {rel}")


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
        from fontTools.otlLib.builder import buildStatTable

        buildStatTable(
            fb.font,
            [
                dict(
                    tag="wght",
                    name="Weight",
                    values=[
                        dict(value=300, name="Light"),
                        dict(value=400, name="Regular", flags=0x2),
                        dict(value=700, name="Bold"),
                    ],
                )
            ],
        )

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

    def test_lower_hybrid_off5_static_and_woff2(self):
        import json
        import uharfbuzz as hb
        from fontTools.ttLib import TTFont
        from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
        import bunsen_off5_hybrid as hyb
        import bunsen_off5_lower as lower

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            otc = self._build_synthetic_otc(d, is_duo=False)
            base_ttf = d / "base.ttf"
            off5.build_off5_font(otc, base_ttf, dedup_cross_face=True, allow_under_64k=True)

            # Build a synthetic hybrid font containing:
            # - a VARC glyph (IVS of U+6C38 + U+E0100)
            # - a TrueType composite glyph (U+3001 referencing U+5026)
            # - a vertical GSUB vert glyph
            # - a dead VARC part glyph (vp00000) that must be pruned after lowering
            tt = TTFont(base_ttf)
            go = tt.getGlyphOrder()
            best = tt.getBestCmap()
            gn_3001 = best[0x3001]
            gn_5026 = best[0x5026]
            varc_gn = next(
                g
                for st in tt["cmap"].tables
                if hasattr(st, "uvsDict")
                for b, g in st.uvsDict.get(0xE0100, [])
                if b == 0x6C38 and g is not None
            )
            comp_gl = Glyph()
            comp_gl.numberOfContours = -1
            c = GlyphComponent()
            c.glyphName = gn_5026
            c.x = 0
            c.y = 0
            c.flags = 0x0002 | 0x0004
            comp_gl.components = [c]
            tt["GLYF"].glyphs[gn_3001] = comp_gl
            tt["GVAR"].variations[gn_3001] = []
            tt.save(base_ttf)

            varc_gid = go.index(varc_gn)
            exp = d / "exp"
            exp.mkdir()
            (exp / "stats.json").write_text(json.dumps({"mode": "Hybrid"}), encoding="utf-8")
            c400 = [{"p": [100, 100, 100, 500, 500, 500, 500, 100], "f": [1, 1, 1, 1]}]
            c700 = [{"p": [80, 80, 80, 520, 520, 520, 520, 80], "f": [1, 1, 1, 1]}]
            ms = [c400, c400, c400, c700, c400, c400, c400, c400, c400, c700, c400]
            (exp / "parts.jsonl").write_text(
                json.dumps({"gn": "vp00000", "uses": 2, "m": ms}) + "\n", encoding="utf-8"
            )
            (exp / "glyphs.jsonl").write_text(
                json.dumps(
                    {
                        "gid": varc_gid,
                        "k": "varc",
                        "refs": [{"gn": "vp00000", "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            hyb_ttf = d / "hyb.ttf"
            hyb.assemble_retrofit(base_ttf, exp, hyb_ttf, iup_tol=6.0, two_weight=True)

            text = "\u6C38\U000E0100\u5026\u3001"
            cps = [ord(ch) for ch in text]

            def shape_pos(path: Path, wght: float | None, vertical: bool = False):
                font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path)), 0))
                if wght is not None:
                    font.set_variations({"wght": wght})
                buf = hb.Buffer()
                buf.add_codepoints(cps)
                buf.guess_segment_properties()
                if vertical:
                    buf.direction = "ttb"
                hb.shape(font, buf, {"vert": True} if vertical else {})
                return [(p.x_advance, p.y_advance, p.x_offset, p.y_offset) for p in buf.glyph_positions]

            for w in (400.0, 700.0):
                out_ttf = d / f"low-{int(w)}.ttf"
                out_w2 = d / f"low-{int(w)}.woff2"
                rep = lower.lower_off5_font(hyb_ttf, out_ttf, woff2_out=out_w2, text=text, wght=w)
                self.assertTrue(out_ttf.exists())
                self.assertTrue(out_w2.exists())
                self.assertLess(rep["num_glyphs"], rep["num_glyphs_before_prune"])
                self.assertTrue(rep["flattened_varc"])

                lf = TTFont(out_ttf)
                self.assertLessEqual(lf["maxp"].numGlyphs, 65535)
                self.assertIn("glyf", lf)
                self.assertNotIn("VARC", lf)
                self.assertNotIn("GLYF", lf)
                self.assertEqual(lf["OS/2"].usWeightClass, int(w))
                self.assertIn(14, {st.format for st in lf["cmap"].tables})

                self.assertEqual(shape_pos(hyb_ttf, w, False), shape_pos(out_ttf, None, False))
                self.assertEqual(shape_pos(hyb_ttf, w, True), shape_pos(out_ttf, None, True))

    def test_lower_plain_off5_keep_vf_and_guard(self):
        import json
        from fontTools.ttLib import TTFont
        import bunsen_off5_hybrid as hyb
        import bunsen_off5_lower as lower

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            otc = self._build_synthetic_otc(d, is_duo=False)
            base_ttf = d / "base.ttf"
            off5.build_off5_font(otc, base_ttf, dedup_cross_face=True, allow_under_64k=True)

            out_vf = d / "plain-vf.ttf"
            rep = lower.lower_off5_font(base_ttf, out_vf, keep_vf=True)
            self.assertTrue(rep["keep_vf"])
            lf = TTFont(out_vf)
            self.assertIn("fvar", lf)
            self.assertIn("gvar", lf)
            self.assertIn("glyf", lf)

            # A VARC/cubic font must reject --keep-vf.
            tt = TTFont(base_ttf)
            varc_gn = next(
                g
                for st in tt["cmap"].tables
                if hasattr(st, "uvsDict")
                for b, g in st.uvsDict.get(0xE0100, [])
                if b == 0x6C38 and g is not None
            )
            varc_gid = tt.getGlyphOrder().index(varc_gn)
            exp = d / "exp"
            exp.mkdir()
            (exp / "stats.json").write_text(json.dumps({"mode": "Hybrid"}), encoding="utf-8")
            c400 = [{"p": [100, 100, 100, 500, 500, 500, 500, 100], "f": [1, 1, 1, 1]}]
            (exp / "parts.jsonl").write_text(
                json.dumps({"gn": "vp00000", "uses": 2, "m": [c400] * 11}) + "\n", encoding="utf-8"
            )
            (exp / "glyphs.jsonl").write_text(
                json.dumps(
                    {
                        "gid": varc_gid,
                        "k": "varc",
                        "refs": [{"gn": "vp00000", "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            hyb_ttf = d / "hyb.ttf"
            hyb.assemble_retrofit(base_ttf, exp, hyb_ttf, iup_tol=6.0, two_weight=True)
            with self.assertRaises(ValueError):
                lower.lower_off5_font(hyb_ttf, d / "bad.ttf", keep_vf=True)

    def test_check_off5_hybrid_and_package_hybrid(self):
        import hashlib
        import json
        from zipfile import ZipFile
        from fontTools.ttLib import TTFont
        import bunsen_off5_hybrid as hyb
        import check_off5_hybrid as qa_mod

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            otc = self._build_synthetic_otc(d, is_duo=False)
            base_ttf = d / "base.ttf"
            gmap = d / "gid-map.json"
            off5.build_off5_font(otc, base_ttf, dedup_cross_face=True, allow_under_64k=True, gid_map_out=gmap)

            tt = TTFont(base_ttf)
            varc_gn = next(
                g
                for st in tt["cmap"].tables
                if hasattr(st, "uvsDict")
                for b, g in st.uvsDict.get(0xE0100, [])
                if b == 0x6C38 and g is not None
            )
            varc_gid = tt.getGlyphOrder().index(varc_gn)
            exp = d / "exp"
            exp.mkdir()
            (exp / "stats.json").write_text(json.dumps({"mode": "Hybrid"}), encoding="utf-8")
            c400 = [{"p": [100, 100, 100, 500, 500, 500, 500, 100], "f": [1, 1, 1, 1]}]
            (exp / "parts.jsonl").write_text(
                json.dumps({"gn": "vp00000", "uses": 2, "m": [c400] * 11}) + "\n", encoding="utf-8"
            )
            (exp / "glyphs.jsonl").write_text(
                json.dumps(
                    {
                        "gid": varc_gid,
                        "k": "varc",
                        "refs": [{"gn": "vp00000", "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            hyb_ttf = d / "BunsenKAGEMincho-OFF5-Hybrid-VF.ttf"
            build_rep = hyb.assemble_retrofit(base_ttf, exp, hyb_ttf, iup_tol=6.0, two_weight=True)
            build_json = d / "build.json"
            build_json.write_text(json.dumps(build_rep), encoding="utf-8")

            qa_rep = qa_mod.check_hybrid_font(
                base_ttf, hyb_ttf, weights=(400.0, 700.0), skip_verify_bin=True
            )
            self.assertEqual(qa_rep["structure"]["broken_glyf_varc_composites"], 0)
            self.assertEqual(qa_rep["shaping"]["mismatches"], 0)
            self.assertEqual(qa_rep["nonblank_audit"]["newly_blank"], 0)
            self.assertEqual(qa_rep["nonblank_audit"]["newly_inked"], 0)
            self.assertTrue(qa_rep["lower_roundtrip"]["passed"])
            qa_json = d / "hybrid-qa.json"
            qa_json.write_text(json.dumps(qa_rep), encoding="utf-8")

            # Build a minimal upstream source ZIP to test package_hybrid.
            src_zip = d / "BunsenKAGEMincho-v0.14.0.zip"
            with ZipFile(src_zip, "w") as z:
                z.writestr("BunsenKAGEMincho-v0.14.0/OFL.txt", "SIL OFL 1.1\n")
                z.writestr("BunsenKAGEMincho-v0.14.0/NOTICE.txt", "Notice\n")
                z.writestr(
                    "BunsenKAGEMincho-v0.14.0/sources.tsv",
                    "face\tgid\tsequences\tvertical_for_gid\tgj_name\tsource\tkey_or_gid\n"
                    "MJ\t0\t\t\t\t.notdef\t\n"
                    "MJ\t2\tU+6C38\t\t\tkage\tu6c38\n",
                )
            out_zip = d / "BunsenKAGEMincho-OFF5-Hybrid-v0.14.0.zip"
            pkg_res = pkg.package_hybrid(
                src_zip,
                hyb_ttf,
                gmap,
                qa_json,
                out_zip,
                hybrid_build_report_path=build_json,
            )
            self.assertGreater(pkg_res["bytes"], 0)
            with ZipFile(out_zip, "r") as z:
                root = out_zip.stem + "/"
                names = set(z.namelist())
                for req in (
                    f"{root}{hyb_ttf.name}",
                    f"{root}bunsen_off5_lower.py",
                    f"{root}QA/hybrid-qa.json",
                    f"{root}QA/hybrid-build.json",
                    f"{root}README.txt",
                    f"{root}SHA256SUMS.txt",
                    f"{root}sources.tsv",
                ):
                    self.assertIn(req, names)
                sums_txt = z.read(f"{root}SHA256SUMS.txt").decode("utf-8")
                for line in sums_txt.splitlines():
                    expected_sha, rel = line.split("  ", 1)
                    actual_sha = hashlib.sha256(z.read(f"{root}{rel}")).hexdigest()
                    self.assertEqual(actual_sha, expected_sha, f"SHA mismatch for {rel}")

    def test_native_off5_full_gsub_gpos_ivs_and_lower(self):
        import json
        import uharfbuzz as hb
        from fontTools.ttLib import TTFont
        import bunsen_off5_hybrid as hyb
        import bunsen_off5_lower as lower

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            exp = d / "pancjk_exp"
            exp.mkdir()
            c400 = [{"p": [100, 100, 100, 900, 900, 900, 900, 100], "f": [1, 1, 1, 1]}]
            c700 = [{"p": [80, 80, 80, 920, 920, 920, 920, 80], "f": [1, 1, 1, 1]}]
            ms_part = [c400, c400, c400, c700, c400, c400, c400, c400, c400, c700, c400]
            (exp / "parts.jsonl").write_text(
                json.dumps({"gn": "vp00000", "uses": 2, "m": ms_part}) + "\n",
                encoding="utf-8",
            )
            (exp / "glyphs.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps({"gid": 2, "k": "flat", "m": [c400, c400, c400, c700], "aw_m": [2400, 2300, 2450, 2600]}),
                        json.dumps({"gid": 3, "k": "flat", "m": [c400, c400, c400, c700]}),
                        json.dumps({"gid": 4, "k": "flat", "m": [c400, c400, c400, c700]}),
                        json.dumps({"gid": 5, "k": "flat", "m": [c400, c400, c400, c700]}),
                        json.dumps({"gid": 6, "k": "varc", "refs": [{"gn": "vp00000", "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}]}),
                        json.dumps({"gid": 7, "k": "flat", "m": [c400, c400, c400, c700]}),
                        json.dumps({"gid": 8, "k": "flat", "m": [c400, c400, c400, c700]}),
                        json.dumps({"gid": 9, "k": "flat", "m": [c400, c400, c400, c700]}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            (exp / "gpos.json").write_text(
                json.dumps(
                    {
                        "chws_pairs": [],
                        "chws_classes": {
                            "class1_glyphs": [["u300d", 2]],
                            "class2_glyphs": [["u300c", 1]],
                            "rules": [{"class1": 2, "class2": 1, "first_value": {"x_advance": -2048}}],
                        },
                        "halt": [{"glyph": "u300c", "value": {"x_placement": -2048, "x_advance": -2048}}],
                        "kern_pairs": [{"first": "A", "second": "V", "first_value": {"x_advance": -200}}],
                        "kern_classes": None,
                        "palt": [],
                        "vchw_pairs": [],
                        "vchw_classes": None,
                        "vhal": [],
                        "vkrn_pairs": [],
                        "vkrn_classes": None,
                        "vpal": [],
                    }
                ),
                encoding="utf-8",
            )
            (exp / "manifest.json").write_text(
                json.dumps(
                    {
                        "upem": 4096,
                        "ascender": 3605,
                        "descent": -491,
                        "style": "Mincho",
                        "family_en": "Native PanCJK Test",
                        "family_ja": "試験PanCJK",
                        "explicit_space": True,
                        "gsub": {
                            "vert": [["u300c", "u300c.vert"]],
                            "jp90": [["u5026", "u5026.jp90"]],
                        },
                        "gpos_file": "gpos.json",
                        "glyphs": [
                            {"gid": 1, "gn": "space", "cp": 0, "cps": [0x0020], "aw": 1147, "ah": 4096},
                            {"gid": 2, "gn": "A", "cp": 0, "cps": [0x0041], "aw": 2400, "ah": 4096},
                            {"gid": 3, "gn": "V", "cp": 0, "cps": [0x0056], "aw": 2300, "ah": 4096},
                            {"gid": 4, "gn": "u300c", "cp": 0, "cps": [0x300C], "aw": 4096, "ah": 4096},
                            {"gid": 5, "gn": "u300d", "cp": 0, "cps": [0x300D], "aw": 4096, "ah": 4096},
                            {"gid": 6, "gn": "u5026", "cp": 0, "cps": [0x5026], "ivs": [[0x5026, 0xE0100]], "aw": 4096, "ah": 4096},
                            {"gid": 7, "gn": "u5026.jp90", "cp": 0, "ivs": [[0x5026, 0xE0101]], "aw": 4096, "ah": 4096},
                            {"gid": 8, "gn": "u300c.vert", "cp": 0, "aw": 4096, "ah": 4096},
                            {"gid": 9, "gn": "u100000", "cp": 0, "cps": [0x100000], "aw": 4096, "ah": 4096},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (exp / "stats.json").write_text(json.dumps({"mode": "Hybrid"}), encoding="utf-8")

            out_ttf = d / "native-pancjk.ttf"
            rep = hyb.assemble_native(exp, out_ttf, iup_tol=6.0, two_weight=True)
            self.assertEqual(rep["gsub_features"], 2)
            self.assertEqual(rep["gpos_features"], 3)

            tt = TTFont(out_ttf)
            self.assertEqual(tt["GSUB"].table.Version, 0x00010002)
            self.assertEqual(tt["GPOS"].table.Version, 0x00010002)
            self.assertEqual(tt["OS/2"].usMaxContext, 2)

            def shape(path: Path, s: str, feats: dict[str, bool], wght: float | None = None, vert: bool = False):
                font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path)), 0))
                if wght is not None:
                    font.set_variations({"wght": wght})
                buf = hb.Buffer()
                buf.add_str(s)
                buf.guess_segment_properties()
                if vert:
                    buf.direction = "ttb"
                hb.shape(font, buf, feats)
                return [(i.codepoint, p.x_advance, p.y_advance, p.x_offset, p.y_offset) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

            # Check variable advance width on 'A' (aw_m: 400->2400, 700->2600)
            self.assertEqual(shape(out_ttf, "A", {}, 400.0)[0][1], 2400)
            self.assertEqual(shape(out_ttf, "A", {}, 700.0)[0][1], 2600)
            # Check GPOS kern / chws / halt
            self.assertEqual(shape(out_ttf, "AV", {"kern": True}, 400.0)[0][1], 2200)
            self.assertEqual(shape(out_ttf, "」「", {"chws": True}, 400.0)[0][1], 2048)
            self.assertEqual(shape(out_ttf, "「", {"halt": True}, 400.0)[0][1], 2048)
            self.assertEqual(shape(out_ttf, "「", {"halt": True}, 400.0)[0][3], -2048)
            # Check GSUB vert / jp90
            self.assertEqual(shape(out_ttf, "「", {"vert": True}, 400.0, True)[0][0], 8)
            self.assertEqual(shape(out_ttf, "\u5026", {"jp90": True}, 400.0)[0][0], 7)

            # Check lowering roundtrip at wght=400 and wght=700 preserves H+V parity
            sample_text = "AV「」\u5026\U000E0101\U00100000"
            for w in (400.0, 700.0):
                low_ttf = d / f"low-{int(w)}.ttf"
                lower.lower_off5_font(out_ttf, low_ttf, text=sample_text, wght=w)
                self.assertEqual(
                    [x[1:] for x in shape(out_ttf, sample_text, {"kern": True, "chws": True}, w, False)],
                    [x[1:] for x in shape(low_ttf, sample_text, {"kern": True, "chws": True}, None, False)],
                )
                self.assertEqual(
                    [x[1:] for x in shape(out_ttf, sample_text, {"vert": True}, w, True)],
                    [x[1:] for x in shape(low_ttf, sample_text, {"vert": True}, None, True)],
                )

    def test_native_off5_partial_varc_residual_and_lower(self):
        import json
        import uharfbuzz as hb
        from fontTools.ttLib import TTFont
        import bunsen_off5_hybrid as hyb
        import bunsen_off5_lower as lower

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            exp = d / "partial_exp"
            exp.mkdir()
            c400 = [{"p": [100, 100, 100, 900, 900, 900, 900, 100], "f": [1, 1, 1, 1]}]
            c700 = [{"p": [80, 80, 80, 920, 920, 920, 920, 80], "f": [1, 1, 1, 1]}]
            r400 = [{"p": [1200, 100, 1200, 900, 1800, 900, 1800, 100], "f": [1, 1, 1, 1]}]
            r700 = [{"p": [1180, 80, 1180, 920, 1820, 920, 1820, 80], "f": [1, 1, 1, 1]}]
            ms_part = [c400, c400, c400, c700, c400, c400, c400, c400, c400, c700, c400]
            (exp / "parts.jsonl").write_text(
                json.dumps({"gn": "vp00000", "uses": 2, "m": ms_part}) + "\n",
                encoding="utf-8",
            )
            (exp / "glyphs.jsonl").write_text(
                json.dumps(
                    {
                        "gid": 2,
                        "k": "varc",
                        "refs": [{"gn": "vp00000", "tx": 0, "ty": 0, "cw": 0.0, "ch": 0.0, "d": 0.0}],
                        "res_m": [r400, r400, r400, r700],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            (exp / "manifest.json").write_text(
                json.dumps(
                    {
                        "upem": 4096,
                        "ascender": 3605,
                        "descent": -491,
                        "style": "Mincho",
                        "family_en": "Partial Test",
                        "family_ja": "部分試験",
                        "glyphs": [{"gid": 2, "gn": "u4E03", "cp": 0x4E03}],
                    }
                ),
                encoding="utf-8",
            )
            (exp / "stats.json").write_text(json.dumps({"mode": "Hybrid"}), encoding="utf-8")

            out_ttf = d / "partial.ttf"
            rep = hyb.assemble_native(exp, out_ttf, iup_tol=6.0, two_weight=True)
            self.assertEqual(rep["parts_added"], 1)
            self.assertEqual(rep["residuals_added"], 1)
            self.assertEqual(rep["varc_glyphs"], 1)

            # Verify non-empty drawing via HarfBuzz at wght=400 and 700 (both part and residual)
            hbf = hb.Font(hb.Face(hb.Blob.from_file_path(str(out_ttf)), 0))
            for w in (400.0, 700.0):
                hbf.set_variations({"wght": w})
                moves = [0]
                df = hb.DrawFuncs()
                df.set_move_to_func(lambda *_: moves.__setitem__(0, moves[0] + 1))
                hbf.draw_glyph(2, df, None)
                self.assertEqual(moves[0], 2, f"expected 2 contours (part+residual) at wght={w}")

            # Verify lowering flattens both part+residual and prunes vp00000 & vr000002
            low_ttf = d / "partial-low.ttf"
            lrep = lower.lower_off5_font(out_ttf, low_ttf, text="\u4E03", wght=700.0)
            self.assertEqual(lrep["num_glyphs"], 2)  # .notdef + u4E03
            lf = TTFont(low_ttf)
            g_name = lf.getBestCmap()[0x4E03]
            self.assertEqual(lf["glyf"][g_name].numberOfContours, 2)


if __name__ == "__main__":
    unittest.main()
