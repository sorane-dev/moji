"""Run the index builder against an actual variable font, including subset renumbering."""

import json
import tempfile
import unittest
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

if __package__:
    from . import build_compare_subsets as compare
    from .test_gothic_axis import variable
else:
    import build_compare_subsets as compare
    from test_gothic_axis import variable


def add_unicode(f):
    table = CmapSubtable.newSubtable(12)
    table.platformID, table.platEncID, table.language = 3, 10, 0
    table.cmap = {65: "g0"}
    f["cmap"].tables.append(table)
    return table


class CompareTests(unittest.TestCase):
    def test_try_real_aliases_and_reject_unreachable_glyphs(self):
        with tempfile.TemporaryDirectory() as temp, variable() as font:
            path = Path(temp) / "tiny.ttf"
            font.save(path)
            face = hb.Font(hb.Face(path.read_bytes()))
            self.assertEqual(
                compare.display_input(face, 1, [(66,), (67,)], [(65,)]), (65,)
            )
            with self.assertRaisesRegex(ValueError, "No input"):
                compare.display_input(face, 1, [(66,)], [])

    def test_gj_pup_inputs_are_taken_from_the_correct_face(self):
        with variable() as font:
            add_unicode(font).cmap.update({0x10022A: "g0", 0x100000: "g0"})
            rows = [
                ["other", chr(0x10022A), "pup", 3, 1],
                ["other2", chr(0x100000), "regular", 3],
            ]
            self.assertEqual(
                compare.gj_chunks(font, rows, True),
                [("pup", [0x10022A], [(1, chr(0x10022A), "")], [])],
            )
            self.assertEqual(compare.gj_chunks(font, rows, False)[0][1], [0x100000])
            self.assertEqual(len(compare.gj_chunks(font, rows)[0][2]), 2)

    def test_verify_actual_woff2_and_invalidated_cache(self):
        with tempfile.TemporaryDirectory() as temp, variable() as f:
            root = Path(temp)
            path = root / "tiny.ttf"
            add_unicode(f)
            f.save(path)
            folder = root / "fonts"
            folder.mkdir()
            tests = [(1, "A", ""), (1, chr(0xF0000), "")]
            job = (path, 0, "test", folder, [(0, [65], tests, [(0xF0000, 1)])], False)
            compare.subset_worker(job)
            out = folder / "test-000.woff2"
            record = root / "fonts-cache" / (out.name + ".json")
            key = json.loads(record.read_text())["key"]
            self.assertTrue(compare.cached(out, record, key))
            self.assertFalse(compare.cached(out, record, "different"))
            with TTFont(out) as sub:
                self.assertEqual(sub.flavor, "woff2")
                self.assertIn("gvar", sub)
                self.assertEqual(sub.getBestCmap()[65], sub.getBestCmap()[0xF0000])
            with self.assertRaisesRegex(ValueError, "expected GID"):
                compare.verify_woff2(out, tests, {1: 2})
            out.write_bytes(path.read_bytes())
            self.assertFalse(compare.cached(out, record, key))
            compare.subset_worker(job)
            self.assertTrue(compare.cached(out, record, key))

    def test_mismatched_maps_and_pua_collisions(self):
        with tempfile.TemporaryDirectory() as temp, variable() as a, variable() as b:
            add_unicode(a).cmap[0xF0000] = ".notdef"
            add_unicode(b).cmap[0xF0000] = "g0"
            with self.assertRaisesRegex(ValueError, "Incompatible"):
                compare.check_mj_order(a, b)
            path = Path(temp) / "test.ttf"
            # A collision with a real character must not silently remap the input.
            a.save(path)
            with self.assertRaisesRegex(ValueError, "collision"):
                compare.make_subset(
                    path, 0, (0, [65], [], [(65, 0)]), Path(temp) / "bad.woff2"
                )


if __name__ == "__main__":
    unittest.main()
