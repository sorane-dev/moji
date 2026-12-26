"""Verification tests for bunsen_enhance.py improvements (GPOS chws/vchw/kern, Screen cvar/hinting, IVS)."""

from __future__ import annotations

import os
from pathlib import Path
import unittest

import freetype
from fontTools.ttLib import TTCollection
import uharfbuzz as uhb

COMPACT_ENH = Path(os.environ.get("BUNSEN_ENH_COMPACT", "work/v0.14.0/BunsenMincho-enhanced-VF.otc"))
SCREEN_ENH = Path(os.environ.get("BUNSEN_ENH_SCREEN", "work/v0.14.0/BunsenMinchoScreen-enhanced-VF.otc"))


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


@unittest.skipUnless(COMPACT_ENH.exists(), f"Missing {COMPACT_ENH}")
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

        # Dense kanji '鬱' must remain strictly monotonic in ink across weights
        face = freetype.Face(str(COMPACT_ENH), index=0)
        face.set_pixel_sizes(0, 64)
        inks = []
        for w in (300, 400, 500, 700):
            face.set_var_design_coords([w])
            face.load_char("鬱", freetype.FT_LOAD_RENDER | freetype.FT_LOAD_NO_HINTING)
            inks.append(sum(face.glyph.bitmap.buffer))
        self.assertEqual(inks, sorted(inks))
        self.assertGreater(inks[-1], inks[0])


@unittest.skipUnless(SCREEN_ENH.exists(), f"Missing {SCREEN_ENH}")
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


if __name__ == "__main__":
    unittest.main()
