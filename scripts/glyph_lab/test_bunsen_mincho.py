"""Offline tests for the two-face Mincho builder and its release checks."""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.tables._g_v_a_r import table__g_v_a_r
from fontTools.ttLib.tables.TupleVariation import TupleVariation

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bunsen_mincho as mincho
import mincho_quality as qa
import package_mincho
from compact_collection import combine, inspect
from duo_otc import digest
from test_bunsen_enhance import _build_synthetic_vf, _rect_glyph


class MinchoTests(unittest.TestCase):
    def test_reviewed_edits(self):
        edits = mincho.read_edits()
        self.assertEqual(
            {key: len(values) for key, values in edits.items()}, {"MJ": 48, "GJ": 14}
        )
        counts = [
            len({e.point for e in group})
            for face in edits.values()
            for group in face.values()
        ]
        self.assertCountEqual(counts, [1] * 59 + [2] * 2 + [4])
        self.assertEqual(
            sum(len(group) for face in edits.values() for group in face.values()), 70
        )
        self.assertEqual(edits["MJ"][45287][0].point, 189)
        self.assertEqual([e.record for e in edits["GJ"][8361]], [2])

    def test_report_describes_the_reviewed_ledger_and_font(self):
        path = mincho.LEDGER.parent / "samples" / (package_mincho.NAME + ".json")
        report = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(report["version"], mincho.VERSION)
        self.assertEqual(report["previous_otc_sha256"], mincho.BASE_SHA)
        self.assertEqual(report["ledger_sha256"], digest(mincho.LEDGER))
        collection = report["collection"]
        self.assertEqual(collection["sha256"], package_mincho.OTC_SHA)
        edits = mincho.read_edits()
        self.assertEqual([face["face"] for face in collection["faces"]], list(edits))
        for face in collection["faces"]:
            count = len(edits[face["face"]])
            self.assertEqual(face["changed"], count)
            self.assertEqual(face["axis"]["before"]["new_hits"], count)
            self.assertEqual(face["axis"]["after"]["new_hits"], 0)
            self.assertEqual(face["axis"]["normalized_after"]["glyphs"], count)
        self.assertEqual(collection["text_variants"]["pairs"], 10)

    def test_duplicate_and_negative_addresses(self):
        rows = mincho.LEDGER.read_text().splitlines()
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "motion.tsv"
            p.write_text("\n".join([*rows, rows[1]]))
            with self.assertRaisesRegex(ValueError, "Duplicate edit"):
                mincho.read_edits(p)
            for field in ("gid", "record", "point"):
                cells = rows[1].split("\t")
                cells[rows[0].split("\t").index(field)] = "-1"
                p.write_text("\n".join([rows[0], "\t".join(cells), *rows[2:]]))
                with self.assertRaisesRegex(ValueError, "Invalid address"):
                    mincho.read_edits(p)

    def test_guard_phantoms_and_stale_coordinates(self):
        item = mincho.Edit("MJ000001", 650, 0, 0, (3, -1), (4, -1))
        record = TupleVariation({"wght": (0, 1, 1)}, [(3, -1)] * 5)
        for bad in (
            replace(item, record=1),
            replace(item, point=1),
            replace(item, old=(3, 1)),
        ):
            with self.assertRaises(ValueError):
                mincho.apply([record], [bad])
        mincho.apply([record], [item])
        self.assertEqual(record.coordinates, [(4, -1)] + [(3, -1)] * 4)

    def test_wrong_source_cannot_create_output(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "out"
            with self.assertRaisesRegex(ValueError, "regular Mincho"):
                mincho.build(mincho.LEDGER, target)
            with self.assertRaisesRegex(ValueError, "original"):
                package_mincho.package(mincho.LEDGER, target, 1, "python")
            self.assertFalse(target.exists())

    def test_compiled_two_face_round_trip(self):
        # Force the 32-bit gvar offsets used in both real faces on a six-glyph fixture.
        def long_offsets(offsets):
            return struct.pack(f">{len(offsets)}I", *offsets), 1

        with (
            TemporaryDirectory() as tmp,
            patch.object(table__g_v_a_r, "compileOffsets_", side_effect=long_offsets),
        ):
            root = Path(tmp)
            font = root / "test.ttf"
            _build_synthetic_vf(font)
            with TTFont(font) as f:
                f["name"].setName("old ID", 3, 3, 1, 1033)
                f["name"].setName("Version 0.22.0", 5, 3, 1, 1033)
                f.save(font)
            source = root / "source.otc"
            combine([font, font], source)
            target = root / "target.otc"
            before = digest(source)
            edits = {
                key: {1: [mincho.Edit(key + "000001", 610, 1, 0, (-20, 0), (-19, 0))]}
                for key in mincho.COUNTS
            }
            with (
                patch.multiple(mincho, BASE_SHA=before, COUNTS={"MJ": 6, "GJ": 6}),
                patch.object(mincho, "read_edits", return_value=edits),
            ):
                faces = mincho.build(source, target)
                self.assertEqual(inspect(target), faces)
                self.assertEqual(mincho.build(source, target), faces)
                self.assertEqual(digest(source), before)
                with self.assertRaisesRegex(ValueError, "refusing to replace"):
                    mincho.build(source, source)
            with (
                TTCollection(source, lazy=True, recalcTimestamp=False) as old,
                TTCollection(target, lazy=True, checkChecksums=2) as new,
            ):
                for i, group in enumerate(edits.values()):
                    qa.verify_tables(old[i], new[i], group)
                    self.assertEqual(
                        old[i]["gvar"].variations["A"][1].coordinates[0], (-20, 0)
                    )
                    self.assertEqual(old[i]["name"].getDebugName(5), "Version 0.22.0")
                    self.assertIn("0.23.0", new[i]["name"].getDebugName(3))
                    self.assertEqual(new[i]["name"].getDebugName(5), "Version 0.23.0")
                    self.assertEqual(
                        new[i]["gvar"].variations["A"][1].coordinates[0], (-19, 0)
                    )
                    with self.assertRaisesRegex(ValueError, "coverage"):
                        qa.verify_tables(old[i], new[i], {})

    def test_lost_and_joined_regions_are_not_net_counts(self):
        self.assertEqual(qa.events([2, 3, 0, 4], [1, 1, 5, 0]), {(0, 1), (3,)})
        self.assertEqual(qa.events([2, 2, 0], [1, 1, 1]), set())
        self.assertEqual(qa.events([1, 0], [0, 1]), {(0,)})

    def test_binary_and_grayscale_variant_collapses_fail_individually(self):
        # In the second case the pair was already identical after thresholding.
        for pixels in ((0, 128, 0, 127), (1, 2, 1, 1)):
            with (
                patch.object(qa.ft, "Face"),
                patch.object(qa, "render", side_effect=[np.array([x]) for x in pixels]),
                self.assertRaisesRegex(ValueError, "New IVS match"),
            ):
                qa.check_text_pair(("old", "new", 1, 2))

    def test_contact_entirely_between_integer_weights(self):
        if (
            not shutil.which("pkg-config")
            or subprocess.run(
                ["pkg-config", "--exists", "freetype2"], check=False
            ).returncode
        ):
            self.skipTest("FreeType development files unavailable")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            font = root / "corner.ttf"
            checker = root / "check"
            _build_synthetic_vf(font)
            with TTFont(font) as f:
                # Two rectangles overlap only inside a narrow region just below 700.
                g = _rect_glyph(
                    [
                        (200, 0),
                        (200, 400),
                        (500, 400),
                        (500, 0),
                        (520, 50),
                        (520, 350),
                        (800, 350),
                        (800, 50),
                    ]
                )
                g.numberOfContours = 2
                g.endPtsOfContours = [3, 7]
                f["glyf"]["A"] = g
                f["gvar"].variations["A"] = [
                    TupleVariation(
                        {"wght": (16380 / 16384, 16382 / 16384, 1.0)},
                        [(0, 0)] * 4 + [(-50, 0)] * 4 + [(0, 0)] * 4,
                    )
                ]
                f.save(font)
            qa.sweep.compile_checker(checker)
            qa.sweep.inspect(font, 0, root, 1, checker)
            self.assertEqual(
                qa.sweep.read_native(root / "axis-0.tsv")[1]["new_hits"], 0
            )
            self.assertEqual(
                qa.check_blends(font, 0, [2], checker, 1)["positions"], 131073
            )
            with self.assertRaisesRegex(ValueError, "Normalized axis regression"):
                qa.check_blends(font, 0, [1], checker, 1)

    def test_counter_must_recur_at_the_same_weight_and_location(self):
        observations = {
            (400, 256): [1, 2],
            (300, 256): [1, 2],
            (700, 256): [0, 2],
            (400, 384): [1, 2],
            (300, 384): [0, 2],
            (700, 384): [1, 0],
        }
        faces = {w: w for w in (300, 400, 700)}
        with (
            patch.object(qa, "reference", return_value=None),
            patch.object(
                qa, "observed", side_effect=lambda _, w, g, s: observations[w, s]
            ),
        ):
            self.assertEqual(qa.counter_history(faces, 22), 1)
            observations[400, 384] = [0, 2]
            observations[700, 384] = [0, 2]
            self.assertEqual(qa.counter_history(faces, 22), 1)
            for size in qa.SCALES:
                observations[400, size] = observations[300, size] = [1, 2]
                observations[700, size] = [0, 2]
            self.assertEqual(qa.counter_history(faces, 22), len(qa.SCALES))

    def test_offline_specimen_distinguishes_equal_size_releases(self):
        info = {
            "name": mincho.FILENAME,
            "faces": [{"sha256": "m"}, {"sha256": "g"}],
            "bytes": 100,
        }
        html = package_mincho.specimen(
            'const catalog={"other":{}};',
            {**info, "sha256": "old"},
            {**info, "sha256": "new"},
        )
        catalog = json.loads(html.removeprefix(b"const catalog=")[:-1])
        self.assertEqual(catalog["old"]["version"], "0.22.0")
        self.assertEqual(catalog["new"]["version"], "0.23.0")
        self.assertFalse(catalog["new"]["old"])
        self.assertEqual(catalog["new"]["faces"], ["m", "g"])
        self.assertIn("other", catalog)


if __name__ == "__main__":
    unittest.main()
