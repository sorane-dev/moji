"""Offline regression tests for v0.14.0 JIS X 0213:2004 defaults, jp90, and backward-compat PUP."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO_ROOT = Path(__file__).resolve().parent.parent
LAB = Path(__file__).resolve().parent / "glyph_lab"
sys.path.insert(0, str(LAB))

import bunsen_jis2013_pup as jp  # noqa: E402


class Jis2013PupTests(unittest.TestCase):
    def test_data_tables_are_clean_and_non_overlapping(self):
        ov, pup = jp.load_tables()
        defaults = ov["default_overrides"]
        jp90 = ov["jp90_substitutions"]
        mj_pup = pup["mj_pup"]
        comb_pup = pup["combining_pup"]

        self.assertEqual(len(defaults), 122)
        self.assertEqual(len(jp90), 160)
        self.assertEqual(len(mj_pup), 10209)
        self.assertEqual(len(comb_pup), 202)

        # Unique bare codepoints in default_overrides.
        ov_cps = [jp.parse_cp(x["codepoint"]) for x in defaults]
        self.assertEqual(len(ov_cps), len(set(ov_cps)))
        for x in defaults:
            self.assertNotEqual(x["from_post_name"], x["to_post_name"])
            self.assertTrue(x.get("from_ivs") and x.get("to_ivs"))

        # Unique source glyphs in jp90_substitutions.
        jp90_srcs = [jp.parse_ivs(x["from_ivs"]) for x in jp90]
        self.assertEqual(len(jp90_srcs), len(set(jp90_srcs)))
        for x in jp90:
            self.assertNotEqual(x["from_ivs"], x["to_ivs"])

        # Zero collisions between mj_pup and combining_pup codepoints.
        mj_cps = [jp.parse_cp(x["pup"]) for x in mj_pup]
        comb_cps = [jp.parse_cp(x["pup"]) for x in comb_pup]
        self.assertEqual(len(mj_cps), len(set(mj_cps)))
        self.assertEqual(len(comb_cps), len(set(comb_cps)))
        self.assertTrue(set(mj_cps).isdisjoint(comb_cps))
        self.assertTrue(all(0x101000 <= c <= 0x104295 for c in mj_cps))
        self.assertTrue(all(0x10022A <= c <= 0x1002F3 for c in comb_cps))

        # Verify generated data tables do not reference mji.00602 and PUP is registered in sources.json.
        self.assertNotIn("mji.00602", json.dumps(ov))
        self.assertNotIn("mji.00602", json.dumps(pup))
        sources = json.loads((REPO_ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
        self.assertIn("backward-compat-pup", json.dumps(sources))

    def test_editions_reject_wrong_source_hash(self):
        edition = jp.EDITIONS[0]
        ov, pup = jp.load_tables()
        with TemporaryDirectory() as tmp:
            bad = Path(tmp) / edition.filename
            bad.write_bytes(b"invalid otc")
            with self.assertRaisesRegex(ValueError, "wrong source SHA-256"):
                jp.build_edition(bad, Path(tmp) / "out", edition, ov, pup)
            self.assertFalse((Path(tmp) / "out").exists())

    def test_compute_component_offsets_prevents_overlap(self):
        # Latin grave centered and lifted above base.
        dx1, dy1, dx2, dy2, aw = jp.compute_component_offsets(
            "u0300",
            [(100.0, 0.0), (1800.0, 2000.0)],
            (100, 0, 1800, 2000),
            2048,
            (200, 2050, 1200, 3000),
            1400,
        )
        self.assertEqual((dx1, dy1, aw), (0, 0, 2048))
        self.assertGreaterEqual(2050 + dy2, 2000 + 260)

        # Tone-bar ligature side by side.
        dx1, dy1, dx2, dy2, aw = jp.compute_component_offsets(
            "u02e5",
            [(150.0, 0.0), (1750.0, 3000.0)],
            (150, 0, 1750, 3000),
            2048,
            (150, 0, 1750, 3000),
            2048,
        )
        self.assertEqual((dx1, dy1, dx2, dy2, aw), (0, 0, 2048, 0, 4096))

        # Gothic zero-width negative-X dakuten normalized into [0, 4096] and refined to >= 130 separation.
        c1_pts = [(300.0, 0.0), (3500.0, 3200.0)]
        c2_pts = [(-1080.0, 2736.0), (-94.0, 3569.0)]
        dx1, dy1, dx2, dy2, aw = jp.compute_component_offsets(
            "u3099",
            c1_pts,
            (300, 0, 3500, 3200),
            4096,
            (-1080, 2736, -94, 3569),
            0,
        )
        self.assertEqual(aw, 4096)
        self.assertLessEqual(-94 + dx2, 4096)
        dx1, dy1, dx2, dy2, sx1, min_dist = jp._refine_kana_clearance_at_bold(
            c1_pts, [(0.0, 0.0), (0.0, 0.0)],
            c2_pts, [(0.0, 0.0), (0.0, 0.0)],
            dx1, dy1, dx2, dy2,
            anchor_x1=300.0,
        )
        self.assertGreaterEqual(min_dist, 130.0)
        self.assertLessEqual(1.0 - sx1, 0.2)

    def test_v014_report_matches_editions_when_present(self):
        report_path = LAB / "samples" / f"jis2013-pup-v{jp.VERSION}.json"
        if not report_path.exists():
            self.skipTest(f"{report_path.name} not yet generated")
        data = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], jp.VERSION)
        self.assertEqual(data["defaultOverrideCount"], 122)
        self.assertEqual(data["jp90Count"], 160)
        self.assertEqual(data["mjPupCount"], 10209)
        self.assertEqual(data["combiningPupCount"], 202)
        self.assertEqual(data["selectionChecksTotal"], 100)
        self.assertEqual(len(data["collections"]), len(jp.EDITIONS))
        for e, col in zip(jp.EDITIONS, data["collections"], strict=True):
            self.assertEqual(col["name"], e.filename)
            self.assertLessEqual(col["bytes"], jp.MAX_OTC_BYTES)
            self.assertEqual(len(col["faces"]), len(e.groups))
            mj = col["faces"][0]
            self.assertEqual(mj["defaultOverrides"], 122)
            self.assertEqual(mj["jp90Pairs"], 160)
            self.assertEqual(mj["mjPup"], 10209)
            if e.is_duo:
                self.assertEqual(mj["combiningPup"], 202)
            else:
                self.assertEqual(col["faces"][1]["combiningPup"], 202)
                self.assertEqual(col["faces"][1]["monotonicCheck"]["checked"], 202)
                self.assertEqual(col["faces"][1]["monotonicCheck"]["nonMonotonic"], 0)
            for face in col["faces"]:
                self.assertTrue(face["ots"] and face["fontconfig"])
                self.assertEqual(face["selectionChecks"], 10)


if __name__ == "__main__":
    unittest.main()
