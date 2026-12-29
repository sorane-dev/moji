"""Small, offline tests for the separate Mincho RC and Gothic Regular proof."""

import csv
import sys
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._f_v_a_r import NamedInstance

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bunsen_candidates as bc
import bunsen_preview as bp
import check_gothic_proof as audit
import check_mincho_fractions as fractions
from bunsen_gothic import audit_gothic
from bunsen_gothic import proof_metrics as pm
from bunsen_gothic import proof_positions as positions
from bunsen_gothic import static_proof as proof
from bunsen_gothic.gothic_screen import Enclosures
from probe_bunsen_024 import regular
from test_bunsen_enhance import _build_synthetic_vf

RECT = "250,120 250,1120 850,1120 850,120"
HOLE = "400,300 700,300 700,900 400,900"
HEADER = "round\tgid\tid\tdonor\tnote\n"


class ProofTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.vf = self.folder / "original.ttf"
        self.fixed = self.folder / "fixed.ttf"
        _build_synthetic_vf(self.vf)
        with TTFont(self.vf) as font:
            table = font["name"]
            table.setName("元の名前", 1, 3, 1, 0x411)
            for key in (3, 4, 5, 6, 16, 25):
                table.setName("Original", key, 3, 1, 0x409)
            table.setName("Old Regular", 4, 1, 0, 0)
            inst = NamedInstance()
            inst.coordinates = {"wght": 300}
            inst.subfamilyNameID = table.addName("Light")
            inst.postscriptNameID = table.addName("BunsenMincho-Light")
            font["fvar"].instances.append(inst)
            font["hmtx"]["A"] = (2048, 200)
            builder = FontBuilder(font=font)
            builder.setupVerticalMetrics(
                {
                    n: (2048, 1801 - getattr(font["glyf"][n], "yMax", 0))
                    for n in font.getGlyphOrder()
                }
            )
            builder.setupVerticalHeader(ascent=1024, descent=-1024)
            font.save(self.vf)
            regular(font, 0)
            font.save(self.fixed)
        self.edits = {1: proof.Edit(2, 1, "MJ000001", "self", "囲み", (RECT, HOLE))}

    def test_name_restored_from_preview_per_face(self):
        for kind, path, jp, ps in (
            ("Mincho", self.vf, "文選明朝", "BunsenMinchoGJFace"),
            ("Gothic", self.fixed, "文選ゴシック", "BunsenGothicGJ"),
        ):
            for i in (0, 1):
                with self.subTest(kind=kind, face=i), TTFont(path) as font:
                    bp.stamp(font, i, kind=kind)
                    self.assertIn("Preview", font["name"].getDebugName(6))
                    bp.check_face(font, kind, i)
                    edition = bc.EDITIONS[kind]
                    bp.stamp(font, i, kind=kind, edition=edition)
                    bp.check_face(font, kind, i, edition)
                    names = font["name"]
                    self.assertEqual(
                        names.getName(1, 3, 1, 0x411).toUnicode(),
                        jp + (" GJ面" if i else ""),
                    )
                    self.assertEqual(
                        names.getDebugName(6),
                        (ps if i else f"Bunsen{kind}") + "-Regular",
                    )
                    self.assertNotIn(
                        "Preview", str([n.toUnicode() for n in names.names])
                    )
                    if kind == "Gothic" and not i:
                        self.assertEqual(
                            names.getName(4, 1, 0, 0).toUnicode(),
                            "Bunsen Gothic MJ Regular",
                        )
                    if kind == "Mincho":
                        inst = font["fvar"].instances[0]
                        self.assertEqual(
                            names.getDebugName(inst.postscriptNameID),
                            names.getDebugName(25) + "-Light",
                        )

    def test_fixed_glyph_round_trip(self):
        saved = self.folder / "proof.ttf"
        with TTFont(self.fixed, recalcBBoxes=False) as font:
            proof.apply(font, self.edits, None)
            self.assertEqual(font["hmtx"]["A"], (2048, 250))
            self.assertEqual(font["vmtx"]["A"], (2048, 1801 - 1120))
            font.save(saved)
        with TTFont(self.fixed) as old, TTFont(saved) as new:
            proof.verify(old, new, self.edits)
            with self.assertRaisesRegex(ValueError, "Unexpected glyph changes"):
                proof.verify(old, new, {})
            new["vmtx"]["A"] = (2048, 1802 - 1120)
            with self.assertRaisesRegex(ValueError, "Origin changed"):
                proof.verify(old, new, self.edits)
            new["vmtx"]["A"] = (2048, 1801 - 1120)
            new["hmtx"]["V"] = (1001, 100)
            with self.assertRaisesRegex(ValueError, "Unexpected hmtx"):
                proof.verify(old, new, self.edits)

    def test_refuse_unreviewed_inputs(self):
        with TTFont(self.vf) as font, self.assertRaisesRegex(ValueError, "static"):
            proof.apply(font, self.edits, None)
        with TTFont(self.fixed) as font:
            src = font["glyf"]["A"]
            with self.assertRaisesRegex(ValueError, "Missing IPAex"):
                proof.edited(font, proof.Edit(1, 1, "A", "aj1", "", ()), None)
            with self.assertRaisesRegex(ValueError, "global bounds"):
                proof.replace(
                    font, 1, proof.outline(src, (RECT.replace("250,", "-1800,"),))
                )
            with self.assertRaisesRegex(ValueError, "metrics"):
                proof.replace(font, 2, src)
            for rings in (
                (True,),
                (0, 0),
                (1,),
                (-1,),
                ("x,4",),
                ("~0,40000",),
                ("1,2 3,4",),
            ):
                with self.subTest(rings=rings), self.assertRaises(ValueError):
                    proof.outline(src, rings)

    def test_winding_self_crossing_and_mixed_contour_types(self):
        with TTFont(self.fixed) as font:
            src = font["glyf"]["A"]
            g = proof.outline(src, (RECT, HOLE))
            pm.verify_geometry(g)
            copy = proof.outline(g, (0, "400,300 700,300 700,900 ~500,850 400,900"))
            self.assertEqual(list(copy.coordinates[:4]), list(g.coordinates[:4]))
            self.assertFalse(copy.flags[7] & 1)
            pm.verify_geometry(copy)
            for invalid in (
                (RECT, " ".join(reversed(HOLE.split()))),
                ("0,0 50,50 0,50 50,0",),
            ):
                with self.assertRaises(ValueError):
                    pm.verify_geometry(proof.outline(src, invalid))

    def test_audit_accepts_static_only_when_expected(self):
        case = self.folder / "sample.tsv"
        case.write_text("gid\tname\tcodepoints\n1\tA\tU+0041\n")
        for file, mode in ((self.vf, False), (self.fixed, True)):
            result = audit_gothic.audit(file, self.fixed, case, static=mode)
            self.assertEqual((result["checked"], result["flagged"]), (1, 0))
        with self.assertRaisesRegex(ValueError, "static Regular"):
            audit_gothic.audit(self.vf, self.fixed, case, static=True)

    def test_mincho_sample_and_variation_support(self):
        sample = fractions.sample()
        self.assertEqual(sum(map(len, sample.values())), 3046)
        self.assertIn(46768, sample["MJ"])
        with TTFont(self.vf) as font:
            self.assertTrue(
                next(iter(fractions.outline(font, "MJ", 1))).startswith("1 6 2")
            )
            font["gvar"].variations["A"][0].axes["wght"] = (-1.0, -0.5, 0.0)
            with self.assertRaisesRegex(ValueError, "support"):
                list(fractions.outline(font, "MJ", 1))


class ScreenTests(unittest.TestCase):
    def test_filled_unbounded_and_shared_white(self):
        mask = np.zeros((384, 384), dtype=np.uint8)
        mask[90:190, 80:200] = 255
        mask[100:180, 90:135] = mask[100:180, 145:190] = 0
        ref = Enclosures(mask, 290)

        def inspect(result):
            return pm.screen_flags(ref, result, 290, 256, (0, 0))

        self.assertEqual(inspect(mask), (0, 0, 0))
        filled = mask.copy()
        filled[100:180, 90:135] = 255
        self.assertEqual(inspect(filled), (1, 0, 0))
        open_top = mask.copy()
        open_top[90:100, 90:135] = 0
        self.assertEqual(inspect(open_top), (0, 1, 0))
        joined = mask.copy()
        joined[100:180, 135:145] = 0
        self.assertEqual(inspect(joined), (0, 0, 1))
        with self.assertRaises(ValueError):
            pm.screen_flags(ref, mask[:32], 290, 256, (0, 0))

    def test_white_cutoff_is_applied_to_both_coverage_and_topology(self):
        mask = np.zeros((384, 384), dtype=np.uint8)
        mask[90:190, 80:200] = 255
        mask[100:180, 90:190] = 0
        ref = Enclosures(mask, 290)
        mask[100:180, 90:190] = 117
        self.assertEqual(pm.screen_flags(ref, mask, 290, 256, (0, 0)), (0, 0, 0))
        self.assertEqual(
            pm.screen_flags(ref, mask, 290, 256, (0, 0), cut=96), (1, 0, 0)
        )
        self.assertEqual(
            pm.screen_flags(ref, mask, 290, 256, (0, 0), cut=160), (0, 0, 0)
        )

    def test_stroke_count_detects_missing_inner_diagonal(self):
        mask = np.zeros((200, 200), bool)
        mask[50:100, 76:88] = True
        mask[50:100, 134:145] = True
        mask[47:58, 76:145] = True
        probe = ("x", 74, 93, 130)
        self.assertEqual(pm.stroke_runs(mask, *probe), 0)
        mask[50:84, 107:118] = True
        self.assertEqual(pm.stroke_runs(mask, *probe), 1)
        self.assertEqual(pm.stroke_runs(mask, "x", 74, 80, 145), 3)
        self.assertEqual(pm.stroke_runs(mask.T, "y", 74, 80, 145), 3)
        for segment in (("z", 74, 80, 145), ("x", -1, 80, 145), ("y", 74, 145, 80)):
            with self.assertRaises(ValueError):
                pm.stroke_runs(mask, *segment)

    def test_join_needs_same_source_pair_at_both_positions(self):
        raw = np.zeros((256, 256), dtype=np.uint8)
        for x in (32, 88, 144):
            raw[48:192, x : x + 12] = 255
        joined = raw.copy()
        joined[48:60, 32:100] = 255
        self.assertEqual(pm.confirmed_joins(raw, raw), 0)
        self.assertEqual(pm.confirmed_joins(raw, joined), 1)
        other = raw.copy()
        other[48:60, 88:156] = 255
        with patch.object(pm, "aligned", return_value=other):
            self.assertEqual(pm.confirmed_joins(raw, joined), 0)
        self.assertEqual(pm.confirmed_joins(raw, np.zeros_like(raw)), 0)
        joined[48:60, 88:156] = 255
        self.assertEqual(pm.confirmed_joins(raw, joined), 3)

    def test_abbreviated_stroke_escapes_component_test(self):
        raw = np.zeros((256, 256), dtype=np.uint8)
        raw[30:170, 30:140] = 255
        raw[84:96, 140:220] = 255
        translated = np.roll(raw, (-6, 4), axis=(0, 1))
        self.assertEqual(pm.stroke_distance(raw, translated), (0, 0))
        short = translated.copy()
        short[:, 180:] = 0
        self.assertEqual(pm.losses(raw, short), (0, 0, 0))
        maximum, share = pm.stroke_distance(raw, short)
        self.assertGreater(maximum, 40)
        self.assertGreater(share, 0)
        with self.assertRaisesRegex(ValueError, "256 px"):
            pm.stroke_distance(raw[:100], short[:100])
        with self.assertRaisesRegex(ValueError, "Empty"):
            pm.stroke_distance(raw, np.zeros_like(raw))

    def test_match_notes_to_persistent_openings(self):
        row = {"gid": "27", "id": "GJ000026", "status": "open", "observation": "隙間"}
        observed = [(27, "GJ000026", 6), (67, "GJ000066", 5)]
        with patch.object(audit, "rows", side_effect=[[row], []]):
            audit.check_openings(observed)
        for bad in (
            [],
            [row, row],
            [dict(row, status="control")],
            [dict(row, observation="")],
        ):
            with (
                patch.object(audit, "rows", side_effect=[bad, []]),
                self.assertRaises(ValueError),
            ):
                audit.check_openings(observed)

    def test_ties_outside_midpoint(self):
        masks = {1: [120, 140], 2: [100, 120], 3: [16, 32]}
        with patch.object(
            pm, "shifted", side_effect=lambda _, k, *a: np.array(masks[k])
        ):
            pairs = pm.tied_pairs(None, {1, 2, 3}, {2}, [(0, 0)])
        # At 128 the first two masks differ. Both are black at 96.
        # At 160 all three are white, but (1, 3) involves no edit.
        self.assertEqual(pairs, {(1, 2), (2, 3)})

    def test_origins_report_new_and_resolved_separately(self):
        jobs = positions.jobs(([(1, 2), (1, 3), (4, 5)], [(1, 2)]), ({1, 2}, {2}))
        self.assertEqual(jobs, {(0, 1, 2): 3, (0, 1, 3): 1, (1, 1, 2): 2})
        raw = "2.14.2\n0 1 2 9 -28 32 96 1 0\n0 1 3 9 0 0 96 0 1\n1 1 2 13 0 0 128 1 1\ncomplete 3\n"
        log = StringIO()
        version, results = positions.summarize(StringIO(raw), jobs, 4, csv.writer(log))
        self.assertEqual(version, "2.14.2")
        self.assertEqual(results["small"]["before"], [0, 1, 0, 0])
        self.assertEqual(results["small"]["new"], [0, 1, 0, 0])
        self.assertEqual(results["text"]["after"], [0, 0, 1, 0])
        self.assertEqual(results["text"]["per_cut"], 13 * 3 * 256)
        self.assertEqual(results["small"]["integer_before"], [0, 0, 0, 0])
        self.assertEqual(results["small"]["integer_after"], [0, 1, 0, 0])
        self.assertEqual(results["text"]["integer_after"], [0, 0, 1, 0])
        self.assertEqual(log.getvalue().strip(), "0,1,3,9,0,0,96,0,1")
        for bad in (raw[:-4], raw.replace("-28", "-27"), raw.replace("0 1 3", "0 1 4")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                positions.summarize(StringIO(bad), jobs, 4, csv.writer(log))


class LedgerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def read(self, row, paths, face="GJ"):
        ids = b"gid\tname\tgj_name\n1\tmj000001\tGJ000701\n"
        (self.folder / f"{face}.json").write_text(paths, encoding="utf-8")
        (self.folder / f"{face}.tsv").write_text(HEADER + row, encoding="utf-8")
        return proof.ledger(face, ids, root=self.folder)

    def test_allowed_donors_are_face_specific(self):
        paths = '{"GJ000701": ["' + RECT + '"]}'
        row = "6\t1\tGJ000701\tacgjm-20260818\t筆端\n"
        self.assertEqual(self.read(row, paths)[1].rings, (RECT,))
        mj = "1\t1\tMJ000001\taj7472\tIPAex\n"
        self.assertEqual(self.read(mj, "{}", "MJ")[1].rings, ())
        for other, data in (
            (row.replace("acgjm-20260818", "aj7472"), paths),
            (row.replace("GJ000701", "GJ000001"), paths),
            (row.replace("筆端", ""), paths),
            (row.replace("6\t1", "2\t1"), paths),
            (row, '{"GJ000701": [0]}'),
            (row, '{"GJ000701": [0], "GJ000701": ["0,0 1,0 0,1"]}'),
            (row, paths[:-1] + ', "GJ000702": [0]}'),
            (row.replace("acgjm-20260818", "self"), "{}"),
            (row + row, paths),
        ):
            with self.subTest(row=other, data=data), self.assertRaises(ValueError):
                self.read(other, data)

    def test_gj_stroke_sources_require_a_matching_id_and_explicit_points(self):
        paths = '{"GJ000701": ["' + RECT + '"]}'
        for label in ("jgj-000701", "gj-catalog/GJ000701"):
            row = f"9\t1\tGJ000701\t{label}\t折れ\n"
            self.assertEqual(self.read(row, paths)[1].rings, (RECT,))
            for invalid, out in (
                (row.replace(label, label[:-1] + "2"), paths),
                (row.replace(label, "self"), paths),
                (row.replace("9\t1", "6\t1"), paths),
                (row, '{"GJ000701": [0]}'),
                (row, "{}"),
            ):
                with self.subTest(data=invalid), self.assertRaises(ValueError):
                    self.read(invalid, out)

    def test_wrong_source_archive_fails_before_extraction(self):
        path = self.folder / f"BunsenGothicPreview-v{bp.VERSION}.zip"
        path.write_bytes(b"broken archive")
        with self.assertRaisesRegex(ValueError, "Unexpected BunsenGothic"):
            bc.unpack(self.folder, self.folder, "Gothic")
        self.assertEqual(list(self.folder.iterdir()), [path])

    def test_packaging_still_defaults_to_the_original_preview(self):
        bp.pack(self.folder, "Test", {"body": b"same bytes"})
        bp.pack(self.folder, "Test", {"body": b"same bytes"}, version="1.0.0-rc.1")
        self.assertEqual(
            {p.name for p in self.folder.iterdir()},
            {"BunsenTest-v0.25.0-preview.1.zip", "BunsenTest-v1.0.0-rc.1.zip"},
        )

    def test_anchor_and_holdout_membership(self):
        anchors = audit.rows("anchors")
        self.assertEqual((len(anchors), len({r["gid"] for r in anchors})), (112, 33))
        edits = set()
        for face in proof.FACES:
            with (proof.ROOT / f"{face}.tsv").open(encoding="utf-8") as stream:
                edits.update(
                    (face, r["gid"]) for r in csv.DictReader(stream, delimiter="\t")
                )
        controls = {
            ("GJ" if r["cohort"].startswith("gj") else "MJ", r["gid"])
            for r in audit.rows("control")
        }
        self.assertEqual(len(controls), 528)
        promoted = {(proof.FACES[i], str(gid)) for i, gid in audit.REVIEWED_CONTROLS}
        self.assertEqual(edits & controls, promoted)
        self.assertEqual(len(controls - edits), 515)
        for row in anchors:
            self.assertIn(("MJ", row["gid"]), edits)


if __name__ == "__main__":
    unittest.main()
