"""Exercise the final font checks and the targeted repair loop on tiny real fonts."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation

if __package__:
    from . import gothic_repair as rep
    from . import gothic_sweep as checks
    from .gothic_collection import apply_edits, label_qa
    from .gothic_data import digest
    from .gothic_fit import trial_font
    from .gothic_gate import sweep
    from .gothic_quality import compare_components, components
    from .gothic_screen import Enclosures
    from .gothic_spikes import marks
else:
    import gothic_repair as rep
    import gothic_sweep as checks
    from gothic_collection import apply_edits, label_qa
    from gothic_data import digest
    from gothic_fit import trial_font
    from gothic_gate import sweep
    from gothic_quality import compare_components, components
    from gothic_screen import Enclosures
    from gothic_spikes import marks


def ring(gap=120, sliver=False):
    pen = TTGlyphPen(None)
    a, b = 1000 - gap // 2, 1000 + gap // 2
    for pts in [
        [(300, 100), (300, 1700), (1700, 1700), (1700, 100)],
        [(a, a), (b, a), (b, b), (a, b)],
    ] + ([[(460, 400), (465, 401), (468, 400)]] if sliver else []):
        pen.moveTo(pts[0])
        for pt in pts[1:]:
            pen.lineTo(pt)
        pen.closePath()
    g = pen.glyph()
    g.recalcBounds(None)
    return g


def variable():
    font = trial_font([ring()])
    fb = FontBuilder(font=font)
    fb.setupNameTable(
        {"familyName": "Proof", "styleName": "Regular", "psName": "Proof-Regular"}
    )
    fb.setupFvar(
        [("wght", 300, 400, 700, "Weight")],
        [
            {
                "location": {"wght": 400},
                "stylename": "Regular",
                "postscriptfontname": "Proof-Regular",
            }
        ],
    )
    shifts = [
        (-20, -20),
        (-20, 20),
        (20, 20),
        (20, -20),
        (49, 49),
        (-49, 49),
        (-49, -49),
        (49, -49),
    ]
    tv = [
        TupleVariation(
            {"wght": (-1, -1, 0)}, [(-x, -y) for x, y in shifts] + [(0, 0)] * 4
        ),
        TupleVariation({"wght": (0, 1, 1)}, shifts + [(0, 0)] * 4),
    ]
    fb.setupGvar({".notdef": [], "g0": tv})
    return font


class AxisTests(unittest.TestCase):
    def test_phantoms_and_group_boundaries(self):
        with variable() as font:
            glyph = font["glyf"]["g0"]
            v = font["gvar"].variations["g0"][0]
            self.assertEqual(len(rep.expanded(glyph, v)), 8)
            v.coordinates[-1] = (1, 0)
            with self.assertRaises(ValueError):
                rep.expanded(glyph, v)
            linked = rep.groups_for(glyph, [(0, 3, 6), (0, 2, 4), (1, 7, 5)], 0, 1)
            self.assertEqual(linked, [list(range(8))])

    def test_slivers_only_remove_small_interior_triangles(self):
        g = ring(sliver=True)
        v = TupleVariation({"wght": (0, 1, 1)}, [(2, -1)] * 11 + [(0, 0)] * 4)
        entry = rep.Entry(g, [v], (2048, 300))
        self.assertTrue(rep.remove_slivers(entry))
        self.assertEqual(list(g.endPtsOfContours), [3, 7])
        self.assertEqual(len(entry.moves[0].coordinates), 12)
        self.assertFalse(rep.remove_slivers(entry))

    def test_short_reversal_is_corrected_without_shortening_a_stem(self):
        pen = TTGlyphPen(None)
        pen.moveTo((100, 100))
        pen.lineTo((100, 1500))
        pen.lineTo((1100, 1500))
        pen.qCurveTo((1090, 1500), (1080, 1460), (1080, 1400))
        pen.lineTo((1080, 100))
        pen.closePath()
        g = pen.glyph()
        g.recalcBounds(None)
        v = TupleVariation(
            {"wght": (0, 1, 1)},
            [(3, 5)] + [None] * (len(g.coordinates) - 1) + [(0, 0)] * 4,
        )
        e = rep.Entry(g, [v], (2048, 100))
        self.assertEqual(marks(g), [2])
        scores = rep.straighten(e)
        self.assertFalse(marks(e.glyph))
        self.assertGreater(e.glyph.coordinates[2][0], 1080)
        self.assertGreater(scores["iou"][256], 0.9998)
        np.testing.assert_array_equal(
            rep.expanded(e.glyph, e.moves[0]), rep.expanded(g, v)
        )

    def test_pixel_projection_matches_expanded_masks_and_accounts_for_baseline(self):
        ref = np.zeros((256, 256), np.uint8)
        ref[16:176, 16:216] = 255
        ref[50:58, 32:48] = 0
        ref[50:58, 64:80] = 0
        expected = Enclosures(ref, 226)
        low = np.zeros((32, 32), np.uint8)
        low[3:23, 2:27] = 255
        low[7, 4:10] = 0
        labels = components(low, True)[0]
        self.assertEqual(expected.measure(labels, 29, 8), (0, 1))
        self.assertEqual(expected.measure(labels, 28, 8), (2, 0))
        big = cv2.resize(low, (256, 256), interpolation=cv2.INTER_NEAREST)
        result = compare_components(
            components(ref, True), components(np.roll(big, -6, axis=0), True), True
        )
        self.assertEqual((result.lost, result.merged), expected.measure(labels, 29, 8))

    def test_names_are_distinct_between_proofs_and_faces(self):
        with variable() as a, variable() as b:
            label_qa(a, 0)
            label_qa(b, 1)
            self.assertNotEqual(a["name"].getDebugName(6), b["name"].getDebugName(6))
            self.assertIn("QA", a["name"].getDebugName(1))
            self.assertEqual(
                b["name"].getDebugName(b["fvar"].instances[0].postscriptNameID),
                "BunsenGothicQAGJ-Regular",
            )

    def test_assembly_guard_rejects_a_changed_subset(self):
        with tempfile.TemporaryDirectory() as temp, variable() as font:
            root = Path(temp)
            path = root / "v.ttf"
            font.save(path)
            sub = root / "corrected.ttf"
            sub.write_bytes(b"changed")
            (root / "edits.json").write_text(
                json.dumps(
                    {
                        "input": digest(path),
                        "subset": digest(path),
                        "index": 0,
                        "gids": [1],
                    }
                )
            )
            with self.assertRaisesRegex(ValueError, "different input"):
                apply_edits(font, root, 0, path)

    def test_real_variable_font_repair_and_completeness(self):
        if (
            not shutil.which("pkg-config")
            or subprocess.run(
                ["pkg-config", "--exists", "freetype2"], check=False
            ).returncode
        ):
            self.skipTest("Requires FreeType development headers")
        with tempfile.TemporaryDirectory() as temp, variable() as f:
            root = Path(temp)
            binary = root / "check"
            path = root / "tiny.ttf"
            f.save(path)
            checks.compile_checker(binary)
            checks.inspect(path, 0, root, 1, binary)
            report = root / "pixels-0.json"
            result = checks.raster(path, 0, report, 1)
            self.assertEqual(result["lost"], 1)
            self.assertEqual(result["blank"], [0])
            self.assertIn("lost", sweep(root, digest(path), 0, f, set())["failed"])
            with self.assertRaisesRegex(ValueError, "incomplete"):
                checks.verify_reports(root, "other digest", 0, 2)
            patch = root / "patch"
            rep.repair(
                SimpleNamespace(
                    font=path, index=0, audit=root, out=patch, binary=binary, workers=1
                )
            )
            with TTFont(path) as fresh:
                apply_edits(fresh, patch, 0, path)
                fixed = root / "fixed.ttf"
                fresh.save(fixed)
            with TTFont(fixed) as after:
                checks.inspect(fixed, 0, root, 1, binary)
                checks.raster(fixed, 0, report, 1)
                self.assertEqual(
                    sweep(root, digest(fixed), 0, after, set())["failed"], []
                )
                self.assertIn(
                    "metrics", sweep(root, digest(fixed), 0, after, {1})["failed"]
                )
            partial = json.loads(report.read_text())
            partial["summary"]["merged"] = 1
            report.write_text(json.dumps(partial))
            with self.assertRaisesRegex(ValueError, "incomplete"):
                checks.verify_reports(root, digest(fixed), 0, 2)
            checks.faces.cache_clear()


if __name__ == "__main__":
    unittest.main()
