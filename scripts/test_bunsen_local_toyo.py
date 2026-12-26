"""Tests for bunsen_local_toyo.py and scripts/glyph_lab/FALLBACK.md."""

from __future__ import annotations

import importlib.util
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "scripts" / "glyph_lab"
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))

import bunsen_local_toyo as toyo  # noqa: E402

HAS_FONTTOOLS = importlib.util.find_spec("fontTools") is not None
OTC_DIR = ROOT / "work" / "jis2013-pup" / "fonts"
FALLBACK_MD = LAB / "FALLBACK.md"


class TestLocalToyoHelpers(unittest.TestCase):
    def test_validate_family_names_accepts_safe_names(self):
        toyo.validate_family_names("Bunsen Mincho Local Toyo", "文選明朝 ローカル当用版")
        toyo.validate_family_names("My Custom Serif", "カスタム明朝")

    def test_validate_family_names_rejects_reserved_tokens(self):
        bad_cases = [
            ("My IPA Font", "文選明朝 ローカル当用版"),
            ("IPAmj Local", "文選明朝 ローカル当用版"),
            ("My GJMincho", "文選明朝 ローカル当用版"),
            ("acgjm Local", "文選明朝 ローカル当用版"),
            ("Bunsen Local", "文選 GJ明朝"),
            ("Bunsen Local", "追加文字行政事務標準明朝 ローカル"),
        ]
        for en, ja in bad_cases:
            with self.subTest(en=en, ja=ja):
                with self.assertRaises(ValueError):
                    toyo.validate_family_names(en, ja)

    def test_jisx0213_codepoints(self):
        cps = toyo.jisx0213_codepoints()
        self.assertIn(0x535A, cps)   # 博
        self.assertIn(0x9BD6, cps)   # 鯖
        self.assertIn(0x20B9F, cps)  # 𠮟 (Plane 2 JIS X 0213)
        self.assertNotIn(0x20000, cps)  # non-JIS Ext-B

    def test_parse_drop_mj_csv_with_header_and_plain_list(self):
        with TemporaryDirectory() as d:
            csv_path = Path(d) / "yobi.csv"
            csv_path.write_text(
                "MJ文字図形名,備考\nMJ000001,予備\nmj000042,テスト\n",
                encoding="utf-8-sig",
            )
            self.assertEqual(
                toyo.parse_drop_mj_csv(csv_path),
                {"MJ000001", "MJ000042"},
            )

            cp932_path = Path(d) / "yobi_cp932.csv"
            cp932_path.write_text(
                "MJ文字図形名,備考\nMJ001234,予備文字\n",
                encoding="cp932",
            )
            self.assertEqual(toyo.parse_drop_mj_csv(cp932_path), {"MJ001234"})

            plain_path = Path(d) / "yobi.txt"
            plain_path.write_text("MJ000100\nmj000200\n# comment\n", encoding="utf-8")
            self.assertEqual(
                toyo.parse_drop_mj_csv(plain_path),
                {"MJ000100", "MJ000200"},
            )

    def test_parse_sources_mj_gids_duo(self):
        with TemporaryDirectory() as d:
            tsv = Path(d) / "sources.tsv"
            tsv.write_text(
                "gid\toriginal_name\tsequences\n"
                "0\t.notdef\t\n"
                "2006\tmj000001\tU+3005\n"
                "2007\tmj000002\tU+3006\n"
                "2008\taj20300\tU+51DE U+E0105\n",
                encoding="utf-8",
            )
            mapping = toyo.parse_sources_mj_gids(tsv)
            self.assertEqual(mapping.get("MJ000001"), {2006})
            self.assertEqual(mapping.get("MJ000002"), {2007})
            self.assertNotIn("AJ20300", mapping)

    def test_fallback_md_xml_and_face_names(self):
        text = FALLBACK_MD.read_text(encoding="utf-8")
        xml_blocks = re.findall(r"```xml\s*\n(.*?)\n```", text, re.DOTALL)
        self.assertEqual(len(xml_blocks), 1, "expected exactly one Fontconfig XML block")
        root = ET.fromstring(xml_blocks[0])
        self.assertEqual(root.tag, "fontconfig")
        self.assertGreaterEqual(len(root.findall("alias")), 8)

        expected_tokens = [
            "BunsenMincho-VF.otc",
            "BunsenMinchoScreen-VF.otc",
            "BunsenKAGEMincho-VF.otc",
            "BunsenKAGEGothic-VF.otc",
            "文選明朝",
            "文選明朝 GJ面",
            "Bunsen Mincho",
            "Bunsen Mincho GJ Face",
            "文選明朝 画面版",
            "文選明朝 画面版 GJ面",
            "Bunsen Mincho Screen",
            "Bunsen Mincho Screen GJ Face",
            "文選KAGE明朝",
            "文選KAGE明朝 GJ面",
            "文選KAGE明朝 EX面",
            "Bunsen KAGE Mincho",
            "Bunsen KAGE Mincho GJ Face",
            "Bunsen KAGE Mincho EX Face",
            "文選KAGEゴシック",
            "文選KAGEゴシック GJ面",
            "文選KAGEゴシック EX面",
            "Bunsen KAGE Gothic",
            "Bunsen KAGE Gothic GJ Face",
            "Bunsen KAGE Gothic EX Face",
        ]
        for token in expected_tokens:
            with self.subTest(token=token):
                self.assertIn(token, text)


@unittest.skipUnless(
    HAS_FONTTOOLS and OTC_DIR.exists(),
    "requires fontTools and local v0.14.0 OTCs in work/jis2013-pup/fonts",
)
class TestLocalToyoEndToEnd(unittest.TestCase):
    def _build_and_check(self, otc_name: str, expected_duo: bool, expected_hint: bool):
        from fontTools.ttLib import TTFont

        with TemporaryDirectory() as d:
            out = Path(d) / f"{otc_name}.ttf"
            res = toyo.build_local_toyo(OTC_DIR / otc_name, out)
            self.assertLessEqual(res["num_glyphs"], 65535)
            self.assertEqual(res["local_use_only"], expected_duo)
            self.assertEqual(res["mj_hinting_preserved"], expected_hint)
            self.assertEqual(res["combining_pup_count"], 202)
            self.assertEqual(res["mj_pup_count"], 10209)
            self.assertTrue(res["gsub_jp90"])

            with TTFont(out) as f:
                cmap = f.getBestCmap()
                self.assertIn(0x20B9F, cmap)   # Plane-2 JIS X 0213 kanji 𠮟
                self.assertIn(0x100000, cmap)  # first GJ
                self.assertIn(0x10FFFD, cmap)  # last GJ
                self.assertIn(0x10022A, cmap)  # first combining PUP
                self.assertIn(0x101000, cmap)  # first MJ PUP
                self.assertIn("fvar", f)
                self.assertIn("avar", f)
                self.assertIn("gvar", f)
                if expected_hint:
                    self.assertIn("fpgm", f)
                    gj_gname = cmap[0x100000]
                    gl = f["glyf"][gj_gname]
                    bc = gl.program.getBytecode() if hasattr(gl, "program") else b""
                    self.assertEqual(len(bc), 0, "imported GJ glyph bytecode must be cleared")
                    mj_gname = cmap[0x9BD6]
                    mj_gl = f["glyf"][mj_gname]
                    mj_bc = mj_gl.program.getBytecode() if hasattr(mj_gl, "program") else b""
                    self.assertGreater(len(mj_bc), 0, "MJ hinting bytecode must remain on Screen")

    def test_duo_compact(self):
        self._build_and_check("BunsenMincho-VF.otc", expected_duo=True, expected_hint=False)

    def test_duo_screen(self):
        self._build_and_check("BunsenMinchoScreen-VF.otc", expected_duo=True, expected_hint=True)

    def test_kage_mincho(self):
        self._build_and_check("BunsenKAGEMincho-VF.otc", expected_duo=False, expected_hint=False)


if __name__ == "__main__":
    unittest.main()
