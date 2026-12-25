"""Small fixtures for source selection, character identity and local proof checks."""

import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import freetype as ft
import numpy as np
import pan_open as op
from pan_codec import mini
from pan_font import overlays
from pan_guard import NAMED, defects
from pan_open_check import aligned, soft
from pan_plan import digest
from pan_shapes import chunk_write
from pan_transform import structure
from pan_variants import families

BASE = 0x9022
VS1 = 0xE0100
VS2 = 0xE0102


class Selection(unittest.TestCase):
    def test_kage_has_no_font_dependency_except_release(self):
        with TemporaryDirectory() as d:
            directory = Path(d)
            ref = directory / "base.otc"
            ref.write_bytes(b"fixture")
            with patch.dict(op.INPUTS, {"release": (ref.name, digest(ref))}):
                self.assertEqual(op.verified(directory, op.KAGE), {"release": ref})
                with self.assertRaises(FileNotFoundError):
                    op.verified(directory, op.CANDIDATE)
                ref.write_bytes(b"not the release")
                with self.assertRaises(ValueError):
                    op.verified(directory, op.KAGE)

    def test_shared_target_never_merges_variants(self):
        codes = [[], [(BASE,)], [(BASE, VS1)], [(BASE, VS2)]]
        cmap = {(BASE,): 79, (BASE, VS1): 79, (BASE, VS2): 80}
        result = op.select(codes, cmap, Counter(cmap.values()))
        self.assertEqual([x["source"] for x in result], ["release", "release", "release", "serif"])
        self.assertEqual([x["ref"] for x in result], [0, 1, 2, 80])
        self.assertEqual(families(result), {BASE: [1, 2, 3]})

    def test_non_matching_alias_and_unmapped_vertical(self):
        codes = [[], [(BASE,), (BASE, VS1)], [(0x20,), (0xA0,)], [], [(0x7C8D,)]]
        cmap = {(BASE,): 200, (BASE, VS1): 201, (0x20,): 2, (0xA0,): 2}
        result = op.select(codes, cmap, Counter(cmap.values()))
        self.assertEqual(
            [x["reason"] for x in result], ["notdef", "multiple_targets", "space", "vertical", "unmapped"]
        )
        self.assertEqual(result[1]["ref"], 1)

    def test_alias_does_not_count_as_a_second_character(self):
        codes = [[], [(BASE,), (BASE, VS1)]]
        cmap = {(BASE,): 79, (BASE, VS1): 79}
        self.assertEqual(op.select(codes, cmap, Counter(cmap.values()))[1]["source"], "serif")
        uses = Counter(cmap.values())
        uses[79] += 1
        self.assertEqual(op.select(codes, cmap, uses)[1]["source"], "release")

    def test_empty_lookup_is_a_valid_kage_plan(self):
        rows = op.select([[], [(BASE,)], [(BASE, VS1)], [], [(0x3000,)]], {}, Counter())
        self.assertEqual([v["source"] for v in rows], ["release"] * 4 + ["space"])
        self.assertEqual([v["ref"] for v in rows], list(range(5)))


class PrintedShape(unittest.TestCase):
    def test_origin_is_not_centered_or_clipped(self):
        a = (np.array([[4, 0, 208]], np.uint8), -2, -1)
        b = (np.array([[208]], np.uint8), 0, -1)
        x, y = aligned(a, b)
        np.testing.assert_array_equal(x, [[4, 0, 208]])
        np.testing.assert_array_equal(y, [[0, 0, 208]])
        self.assertAlmostEqual(soft(a, b), 208 / 212)
        self.assertEqual(soft(b, (b[0], 1, -1)), 0)

    def test_structure_detects_a_lost_stroke_and_a_counter(self):
        a = np.zeros((80, 80), np.uint8)
        a[8:60, 15:65] = 255
        a[25:49, 28:51] = 0
        a[65:71, 10:61] = 255
        self.assertIsNone(structure(a, a))
        b = a.copy()
        b[25:49, 28:51] = 255
        self.assertEqual(structure(a, b), "counter")
        c = a.copy()
        c[65:71] = 0
        self.assertEqual(structure(a, c), "island")

    def test_cubic_encoder_is_readable_as_real_cff(self):
        loop = [[1, 2, 2, 1, 1, 1], [[100, 100], [100, 400], [500, 610], [600, 599], [600, 0], [100, 0]]]
        f, gids = mini([[loop]])
        f.load_glyph(gids[0], ft.FT_LOAD_NO_SCALE)
        self.assertEqual(f.glyph.outline.points, list(map(tuple, loop[1])))
        self.assertEqual(f.glyph.advance.x, 16384)

    def test_motion_edit_cannot_replace_regular(self):
        with TemporaryDirectory() as d:
            base = Path(d)
            raw = base / "00000.json.gz"
            overlays_to_apply = []
            for i in range(2):
                sub = base / str(i)
                sub.mkdir()
                file = sub / raw.name
                meta = dict(axis_only=i == 1)
                chunk_write(file, meta, [dict(gid=10, loops=[[1, 2, 3 + i]])])
                overlays_to_apply.append((sub, dict(config=meta, files={file.name: digest(file)})))
            with self.assertRaisesRegex(ValueError, "regular"):
                overlays(overlays_to_apply, raw, 0)

    def test_exceptions_for_space_and_notdef_do_not_hide_empty_glyphs(self):
        row = dict(bad=0, hits=0, points=0)
        self.assertEqual(list(defects(row, True)), [])
        self.assertIn("unexpected_blank", list(defects(row, False, True)))
        row.update(points=5, hits=1)
        self.assertIn("intersection", list(defects(row, False, True)))
        for w in NAMED:
            row.update({f"a{w}": w, f"s{w}": 2, f"m{w}": 2})
        row["a500"] = 399
        self.assertEqual(list(defects(row)), ["intersection", "frozen"])


if __name__ == "__main__":
    unittest.main()
