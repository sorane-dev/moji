"""Verification tests for bunsen_enhance.py improvements (GPOS chws/vchw/kern, Screen cvar/hinting, IVS)."""

from __future__ import annotations

import importlib.util
import math
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

LAB_DIR = Path(__file__).resolve().parent
if str(LAB_DIR) not in sys.path:
    sys.path.insert(0, str(LAB_DIR))

HAS_ENHANCE_DEPS = all(
    importlib.util.find_spec(m) is not None for m in ("fontTools", "freetype", "uharfbuzz")
)

if HAS_ENHANCE_DEPS:
    import freetype
    from fontTools.fontBuilder import FontBuilder
    from fontTools.ttLib import TTCollection, TTFont, newTable
    from fontTools.ttLib.tables import otTables
    from fontTools.ttLib.tables.TupleVariation import TupleVariation
    from fontTools.ttLib.tables._g_l_y_f import Glyph
    import uharfbuzz as uhb

    import bunsen_enhance as be

COMPACT_ENH = Path(os.environ.get("BUNSEN_ENH_COMPACT", "work/v0.14.0/BunsenMincho-enhanced-VF.otc"))
SCREEN_ENH = Path(os.environ.get("BUNSEN_ENH_SCREEN", "work/v0.14.0/BunsenMinchoScreen-enhanced-VF.otc"))
GOTHIC_ENH = Path(os.environ.get("BUNSEN_ENH_GOTHIC", "work/v0.20.0/BunsenGothic-enhanced-VF.otc"))


def _build_synthetic_vf(path: Path) -> None:
    fb = FontBuilder(2048, isTTF=True)
    fb.setupGlyphOrder([".notdef", "A", "V", "uni300C", "uni300D", "dense"])
    fb.setupCharacterMap({
        0x0041: "A",
        0x0056: "V",
        0x300C: "uni300C",
        0x300D: "uni300D",
        0x9B31: "dense",
    })
    fb.setupGlyf({
        ".notdef": Glyph(),
        "A": _rect_glyph([(200, 20), (600, 1464), (1000, 20), (850, 20), (600, 1100), (350, 20)]),
        "V": _rect_glyph([(100, 1464), (500, 20), (900, 1464), (750, 1464), (500, 350), (250, 1464)]),
        # Opening bracket with >0.48*2048 left blank (xMin=1100)
        "uni300C": _rect_glyph([(1100, 800), (1100, 1400), (1800, 1400), (1800, 1250), (1250, 1250), (1250, 800)]),
        # Closing bracket with >0.48*2048 right blank (xMax=900)
        "uni300D": _rect_glyph([(200, 200), (200, 350), (750, 350), (750, 800), (900, 800), (900, 200)]),
        # Dense glyph: 8 contours, 160 points, with a micro-spike on contour 0
        "dense": _dense_glyph_with_spike(),
    })
    fb.setupHorizontalMetrics({
        ".notdef": (2048, 0),
        "A": (1200, 200),
        "V": (1000, 100),
        "uni300C": (2048, 1100),
        "uni300D": (2048, 200),
        "dense": (2048, 100),
    })
    fb.setupHorizontalHeader(ascent=1802, descent=-246)
    fb.setupNameTable({"familyName": "SynBunsen", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupFvar([("wght", 300.0, 400.0, 700.0, "Weight")], [])

    font = fb.font
    gvar = newTable("gvar")
    gvar.version = 1
    gvar.variations = {}
    for gn in ("A", "V", "uni300C", "uni300D", "dense"):
        g = font["glyf"][gn]
        n = len(g.coordinates)
        d300 = [(-10, 0) if i % 2 == 0 else (10, 0) for i in range(n)] + [(0, 0)] * 4
        d700 = [(20, 0) if i % 2 == 0 else (-20, 0) for i in range(n)] + [(0, 0)] * 4
        if gn == "A":
            # Make A widen in x by +40 at 700 and shrink by -20 at 300
            d300 = [(10 if x < 600 else -10, 0) for (x, _y) in g.coordinates] + [(0, 0)] * 4
            d700 = [(-20 if x < 600 else 20, 0) for (x, _y) in g.coordinates] + [(0, 0)] * 4
        gvar.variations[gn] = [
            TupleVariation({"wght": (-1.0, -1.0, 0.0)}, d300),
            TupleVariation({"wght": (0.0, 1.0, 1.0)}, d700),
        ]
    font["gvar"] = gvar

    # Minimal empty GPOS table with DFLT/hani ScriptList
    gpos = newTable("GPOS")
    gpos.table = otTables.GPOS()
    gpos.table.Version = 0x00010000
    sl = otTables.ScriptList()
    sr = otTables.ScriptRecord()
    sr.ScriptTag = "DFLT"
    sr.Script = otTables.Script()
    sr.Script.DefaultLangSys = otTables.LangSys()
    sr.Script.DefaultLangSys.LookupOrder = None
    sr.Script.DefaultLangSys.ReqFeatureIndex = 0xFFFF
    sr.Script.DefaultLangSys.FeatureIndex = []
    sr.Script.DefaultLangSys.FeatureCount = 0
    sr.Script.LangSysRecord = []
    sr.Script.LangSysCount = 0
    sl.ScriptRecord = [sr]
    sl.ScriptCount = 1
    gpos.table.ScriptList = sl
    gpos.table.FeatureList = otTables.FeatureList()
    gpos.table.FeatureList.FeatureRecord = []
    gpos.table.FeatureList.FeatureCount = 0
    gpos.table.LookupList = otTables.LookupList()
    gpos.table.LookupList.Lookup = []
    gpos.table.LookupList.LookupCount = 0
    font["GPOS"] = gpos
    font.save(path)


def _rect_glyph(pts: list[tuple[int, int]]) -> Glyph:
    from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates, ttProgram
    g = Glyph()
    g.numberOfContours = 1
    g.coordinates = GlyphCoordinates(pts)
    g.flags = bytearray([1] * len(pts))
    g.endPtsOfContours = [len(pts) - 1]
    g.program = ttProgram.Program()
    g.program.fromBytecode(b"")
    return g


def _dense_glyph_with_spike() -> Glyph:
    from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates, ttProgram
    pts = []
    ends = []
    for c in range(9):
        y0 = 100 + c * 140
        if c == 0:
            # 20 points with a 4-unit reversal spike at index 1..2
            contour = [(100, y0), (200, y0), (196, y0), (300, y0), (400, y0), (500, y0), (600, y0), (700, y0), (800, y0), (900, y0),
                       (900, y0 + 60), (800, y0 + 60), (700, y0 + 60), (600, y0 + 60), (500, y0 + 60), (400, y0 + 60), (300, y0 + 60), (200, y0 + 60), (150, y0 + 60), (100, y0 + 60)]
        else:
            contour = [(100 + i * 80, y0) for i in range(10)] + [(820 - i * 80, y0 + 60) for i in range(10)]
        pts.extend(contour)
        ends.append(len(pts) - 1)
    g = Glyph()
    g.numberOfContours = 9
    g.coordinates = GlyphCoordinates(pts)
    g.flags = bytearray([1] * len(pts))
    g.endPtsOfContours = ends
    g.program = ttProgram.Program()
    g.program.fromBytecode(b"")
    return g


@unittest.skipUnless(HAS_ENHANCE_DEPS, "fontTools/freetype/uharfbuzz not installed")
class TestSyntheticEnhancements(unittest.TestCase):
    def test_synthetic_pipeline(self):
        with TemporaryDirectory() as td:
            src = Path(td) / "syn.ttf"
            dst = Path(td) / "syn_out.ttf"
            _build_synthetic_vf(src)
            font = TTFont(src)

            sp = be.repair_micro_spikes(font)
            self.assertGreaterEqual(sp["fixed_glyphs"], 1)

            dn = be.protect_dense_bold_apertures(font)
            self.assertEqual(dn["attenuated_glyphs"], 1)

            hv = be.build_latin_hvar(font)
            self.assertGreaterEqual(hv["hvar_glyphs"], 1)
            self.assertIn("HVAR", font)

            gp = be.enhance_gpos(font)
            self.assertEqual(gp["chws_glyphs"], 2)
            self.assertGreater(gp["kern_pairs"], 0)

            font.save(dst)
            reloaded = TTFont(dst)
            self.assertIn("HVAR", reloaded)

            blob = uhb.Blob.from_file_path(str(dst))
            face = uhb.Face(blob, 0)
            f400 = uhb.Font(face)
            f400.set_variations({"wght": 400.0})
            f700 = uhb.Font(face)
            f700.set_variations({"wght": 700.0})

            def shape_a(fnt):
                b = uhb.Buffer()
                b.add_str("A")
                b.guess_segment_properties()
                uhb.shape(fnt, b, {})
                return b.glyph_positions[0].x_advance

            self.assertGreater(shape_a(f700), shape_a(f400))


def _hb_shape(otc_path: Path, text: str, direction: str = "ltr", features: dict[str, bool] | None = None, face_index: int = 0):
    blob = uhb.Blob.from_file_path(str(otc_path))
    face = uhb.Face(blob, face_index)
    font = uhb.Font(face)
    buf = uhb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    buf.direction = direction
    if direction == "ttb":
        buf.script = "hani"
    uhb.shape(font, buf, features or {})
    return [(info.codepoint, pos.x_advance, pos.y_advance, pos.x_offset, pos.y_offset) for info, pos in zip(buf.glyph_infos, buf.glyph_positions)]


@unittest.skipUnless(HAS_ENHANCE_DEPS and COMPACT_ENH.exists(), f"Missing deps or {COMPACT_ENH}")
class TestCompactEnhancements(unittest.TestCase):
    def test_chws_and_vchw(self):
        off_h = _hb_shape(COMPACT_ENH, "「『テスト』」、。", "ltr", {"chws": False})
        on_h = _hb_shape(COMPACT_ENH, "「『テスト』」、。", "ltr", {"chws": True})
        # First opening bracket '「' before '『' should be tightened by half-em (1024)
        self.assertLess(on_h[0][1], off_h[0][1])
        self.assertEqual(off_h[0][1] - on_h[0][1], 1024)
        # First closing bracket '』' before '、' should be tightened by 1024
        self.assertEqual(off_h[5][1] - on_h[5][1], 1024)

        off_v = _hb_shape(COMPACT_ENH, "「『テスト』」、。", "ttb", {"vchw": False})
        on_v = _hb_shape(COMPACT_ENH, "「『テスト』」、。", "ttb", {"vchw": True})
        # Vertical y_advance is negative; tightening makes |y_advance| smaller (less negative -> larger value)
        self.assertNotEqual(on_v[0][2], off_v[0][2])
        self.assertEqual(abs(off_v[0][2]) - abs(on_v[0][2]), 1024)

    def test_optical_kern(self):
        for pair in ("AV", "VA", "To", "Wa", "ÁV"):
            off_k = _hb_shape(COMPACT_ENH, pair, "ltr", {"kern": False})
            on_k = _hb_shape(COMPACT_ENH, pair, "ltr", {"kern": True})
            self.assertLess(on_k[0][1], off_k[0][1], f"expected negative kern for {pair}")

        for pair in ("HH", "0V", "A0"):
            off_k = _hb_shape(COMPACT_ENH, pair, "ltr", {"kern": False})
            on_k = _hb_shape(COMPACT_ENH, pair, "ltr", {"kern": True})
            self.assertEqual(on_k[0][1], off_k[0][1], f"expected zero kern for {pair}")

    def test_jp90_and_pup_preserved(self):
        jp90_off = _hb_shape(COMPACT_ENH, "葛", "ltr", {"jp90": False})
        jp90_on = _hb_shape(COMPACT_ENH, "葛", "ltr", {"jp90": True})
        self.assertNotEqual(jp90_off[0][0], jp90_on[0][0])

        # Combining PUP U+10022A should still map to non-.notdef GID
        pup = _hb_shape(COMPACT_ENH, "\U0010022A", "ltr", {})
        self.assertGreater(pup[0][0], 0)

    def test_cjk_latin_kern_and_hvar(self):
        # CJK opening bracket before Latin and Latin before closing bracket should kern
        for seq in ("「A", "A」"):
            off_k = _hb_shape(COMPACT_ENH, seq, "ltr", {"kern": False})
            on_k = _hb_shape(COMPACT_ENH, seq, "ltr", {"kern": True})
            self.assertLess(on_k[0][1], off_k[0][1], f"expected negative kern for {seq}")

        # HVAR should exist and widen proportional Latin advance at wght=700
        col = TTCollection(COMPACT_ENH)
        self.assertIn("HVAR", col[0])

        blob = uhb.Blob.from_file_path(str(COMPACT_ENH))
        face = uhb.Face(blob, 0)
        font400 = uhb.Font(face)
        font400.set_variations({"wght": 400.0})
        font700 = uhb.Font(face)
        font700.set_variations({"wght": 700.0})

        def adv_a(fnt):
            b = uhb.Buffer()
            b.add_str("A")
            b.guess_segment_properties()
            uhb.shape(fnt, b, {})
            return b.glyph_positions[0].x_advance

        self.assertGreater(adv_a(font700), adv_a(font400))

    def test_micro_spikes_repaired_and_dense_kanji_monotonic(self):
        import math
        col = TTCollection(COMPACT_ENH)
        for idx in (0, 1):
            f = col[idx]
            glyf = f["glyf"]
            micro_spikes = 0
            for gn in f.getGlyphOrder():
                g = glyf[gn]
                if g.numberOfContours <= 0:
                    continue
                coords = list(g.coordinates)
                start = 0
                for end in g.endPtsOfContours:
                    pts = coords[start : end + 1]
                    n = len(pts)
                    for i in range(n):
                        p0, p1, p2 = pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
                        v1 = (p1[0] - p0[0], p1[1] - p0[1])
                        v2 = (p2[0] - p1[0], p2[1] - p1[1])
                        l1, l2 = math.hypot(*v1), math.hypot(*v2)
                        if l1 > 1e-6 and l2 > 1e-6 and min(l1, l2) <= 24.0:
                            if (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2) < -0.995:
                                micro_spikes += 1
                    start = end + 1
            self.assertEqual(micro_spikes, 0, f"face {idx} still has micro_spikes")

        # Everyday kanji & kana must remain strictly monotonic and keep thin horizontal strokes at 300
        face = freetype.Face(str(COMPACT_ENH), index=0)
        face.set_pixel_sizes(0, 48)
        for ch in ("一", "三", "書", "永", "鬱", "あ", "ア"):
            inks = []
            for w in (300, 400, 500, 700):
                face.set_var_design_coords([w])
                face.load_char(ch, freetype.FT_LOAD_RENDER | freetype.FT_LOAD_NO_HINTING)
                inks.append(sum(face.glyph.bitmap.buffer))
            self.assertEqual(inks, sorted(inks), f"non-monotonic ink for {ch}: {inks}")
            self.assertGreater(inks[-1], inks[0], f"no bold growth for {ch}: {inks}")
            self.assertGreaterEqual(inks[0] / inks[1], 0.84, f"too thin at wght=300 for {ch}: {inks}")


@unittest.skipUnless(HAS_ENHANCE_DEPS and SCREEN_ENH.exists(), f"Missing deps or {SCREEN_ENH}")
class TestScreenEnhancements(unittest.TestCase):
    def test_cvar_present(self):
        col = TTCollection(SCREEN_ENH)
        self.assertIn("cvar", col[0])
        self.assertIn("HVAR", col[0])

    def test_ivs_pairs_distinct_at_12px_and_14px(self):
        pairs = [("博", 9618, 59730), ("直", 57172, 57173), ("𩙺", 54207, 54208), ("𮓜", 58918, 58919)]
        face = freetype.Face(str(SCREEN_ENH), index=0)
        flags = freetype.FT_LOAD_RENDER | freetype.FT_LOAD_TARGET_NORMAL
        for ppem in (12, 14):
            face.set_pixel_sizes(0, ppem)
            for ch, g1, g2 in pairs:
                face.set_var_design_coords([400])
                face.load_glyph(g1, flags)
                b1 = (face.glyph.bitmap.width, face.glyph.bitmap.rows, bytes(face.glyph.bitmap.buffer))
                face.load_glyph(g2, flags)
                b2 = (face.glyph.bitmap.width, face.glyph.bitmap.rows, bytes(face.glyph.bitmap.buffer))
                self.assertNotEqual(b1, b2, f"{ch} collided at {ppem}px")


@unittest.skipUnless(HAS_ENHANCE_DEPS and GOTHIC_ENH.exists(), f"Missing deps or {GOTHIC_ENH}")
class TestGothicEnhancements(unittest.TestCase):
    def test_gothic_stat_hvar_and_gpos(self):
        col = TTCollection(GOTHIC_ENH)
        self.assertIn("STAT", col[0])
        self.assertIn("HVAR", col[0])

        off_h = _hb_shape(GOTHIC_ENH, "「『テスト』」、。", "ltr", {"chws": False})
        on_h = _hb_shape(GOTHIC_ENH, "「『テスト』」、。", "ltr", {"chws": True})
        self.assertEqual(off_h[0][1] - on_h[0][1], 1024)

        off_v = _hb_shape(GOTHIC_ENH, "「『テスト』」、。", "ttb", {"vchw": False})
        on_v = _hb_shape(GOTHIC_ENH, "「『テスト』」、。", "ttb", {"vchw": True})
        self.assertEqual(abs(off_v[0][2]) - abs(on_v[0][2]), 1024)

        for seq in ("AV", "To", "「A", "A」"):
            off_k = _hb_shape(GOTHIC_ENH, seq, "ltr", {"kern": False})
            on_k = _hb_shape(GOTHIC_ENH, seq, "ltr", {"kern": True})
            self.assertLess(on_k[0][1], off_k[0][1], f"expected negative kern for {seq}")

        jp90_off = _hb_shape(GOTHIC_ENH, "葛", "ltr", {"jp90": False})
        jp90_on = _hb_shape(GOTHIC_ENH, "葛", "ltr", {"jp90": True})
        self.assertNotEqual(jp90_off[0][0], jp90_on[0][0])

    def test_gothic_micro_spikes_repaired(self):
        col = TTCollection(GOTHIC_ENH)
        for idx in (0, 1):
            f = col[idx]
            glyf = f["glyf"]
            micro_spikes = 0
            for gn in f.getGlyphOrder():
                g = glyf[gn]
                if g.numberOfContours <= 0:
                    continue
                coords = list(g.coordinates)
                start = 0
                for end in g.endPtsOfContours:
                    pts = coords[start : end + 1]
                    n = len(pts)
                    for i in range(n):
                        p0, p1, p2 = pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
                        v1 = (p1[0] - p0[0], p1[1] - p0[1])
                        v2 = (p2[0] - p1[0], p2[1] - p1[1])
                        l1, l2 = math.hypot(*v1), math.hypot(*v2)
                        if l1 > 1e-6 and l2 > 1e-6 and min(l1, l2) <= 24.0:
                            if (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2) < -0.995:
                                micro_spikes += 1
                    start = end + 1
            self.assertEqual(micro_spikes, 0, f"Gothic face {idx} still has micro_spikes")


if __name__ == "__main__":
    unittest.main()
