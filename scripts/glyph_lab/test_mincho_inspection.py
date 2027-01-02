"""Offline checks for the MJ comparison site and the cross-font checklist."""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection
from noto_bunsen import figure_checks as fc
from noto_bunsen.mincho.inspection import cache, changes, inputs, reviews, sheets
from noto_parts import sha


def face(cp, *, right=160, advance=1000, vertical=1000, move=False):
    """Two slots, with independently variable outlines, advances and mapping."""
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "stroke", "empty"])
    fb.setupCharacterMap({cp: "empty" if move else "stroke"})
    pen = TTGlyphPen(None)
    pen.moveTo((110, 10))
    pen.lineTo((110, 430))
    pen.lineTo((right, 430))
    pen.lineTo((right, 10))
    pen.closePath()
    space = TTGlyphPen(None).glyph()
    fb.setupGlyf({".notdef": space, "stroke": pen.glyph(), "empty": space})
    fb.setupHorizontalMetrics(
        {".notdef": (1000, 0), "stroke": (advance, 110), "empty": (500, 0)}
    )
    fb.setupHorizontalHeader(ascent=880, descent=-120)
    fb.setupVerticalMetrics(
        {".notdef": (1000, 0), "stroke": (vertical, 450), "empty": (1000, 0)}
    )
    fb.setupVerticalHeader(ascent=500, descent=-500)
    fb.setupOS2(usWeightClass=400)
    fb.setupMaxp()
    return fb.font


class Changes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.specs = [
            ("MJ000001", (0x3005,), 2006, 1645, 1),
            ("GJ000001", (0xF0000,), 8, 4, 1),
        ]
        self.old = self.save("review")
        self.new = self.save(
            "candidate", {"right": 210, "advance": 980}, {"vertical": 950}
        )
        self.faces = self.read(self.new)

    def save(self, name, mj=None, gj=None):
        path = self.out / (name + ".otc")
        collection = TTCollection()
        collection.fonts = [face(0x3005, **(mj or {})), face(0xF0000, **(gj or {}))]
        collection.save(path)
        return path

    @staticmethod
    def read(path):
        sig = sha(path)
        return {k: (path, n, sig) for n, k in enumerate(("om", "og"))}

    def test_previous_round_does_not_change_visual_review(self):
        states = {"MJ000001": ["0.007"], "GJ000001": ["seen"]}
        s = changes.audit(
            self.old, self.faces, self.specs, states, self.out, review_round=True
        )
        self.assertEqual((s["compared"], s["changed"], s["recheck"]), (6, 2, 1))
        self.assertEqual(s["figures"], ["MJ000001", "GJ000001"])
        self.assertEqual(states["GJ000001"][0], "seen")
        with (self.out / "round.tsv").open(encoding="utf8") as f:
            mj, gj = csv.DictReader(f, delimiter="\t")
        self.assertEqual(mj["tables"], "glyf+hmtx")
        self.assertEqual(gj["tables"], "vmtx")
        self.assertEqual(mj["before_sha256"], sha(self.old))
        self.assertEqual(mj["after_sha256"], sha(self.new))
        changes.audit(self.old, self.faces, self.specs, states, self.out)
        self.assertEqual(states["GJ000001"][0], "recheck")
        self.assertEqual(states["MJ000001"][0], "0.007")
        self.assertTrue((self.out / "changes.tsv").is_file())

    def test_race_for_identical_specimens(self):
        draft = self.out / "incoming"
        target = self.out / "cached"
        for folder in (draft, target):
            folder.mkdir()
            (folder / "index.json").write_bytes(b"{}")
            (folder / "0.svg").write_bytes(b"<svg/>")
        hashes = {"0.svg": sha(draft / "0.svg")}
        sheets.publish(draft, target, hashes)
        self.assertTrue(draft.exists())
        (target / "0.svg").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Damaged specimen"):
            sheets.publish(draft, target, hashes)
        (target / "index.json").write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "metadata differs"):
            sheets.publish(draft, target, hashes)
        self.assertEqual((target / "index.json").read_bytes(), b"other")
        with self.assertRaises(FileNotFoundError):
            sheets.publish(self.out / "missing", target, hashes)
        sheets.publish(draft, self.out / "new", hashes)
        self.assertTrue((self.out / "new/0.svg").is_file())

    def test_prior_outline_sheet_uses_old_source_gid_and_new_cell(self):
        result = sheets.previous(
            self.old, self.faces, self.specs, ["MJ000001"], self.out, sha(self.old)
        )
        self.assertEqual(list(result), ["om"])
        packed = result["om"]
        self.assertEqual(packed["gids"], [1])
        self.assertEqual(packed["count"], 1)
        self.assertEqual(packed["advance"], [1000])
        svg = (self.out / packed["key"] / "0.svg").read_text(encoding="utf8")
        self.assertIn('id="g1"', svg)
        self.assertIn("cell 0–0", svg)
        self.assertNotIn('id="g0"', svg)
        with self.assertRaisesRegex(ValueError, "Wrong prior input"):
            sheets.previous(
                self.old,
                self.faces,
                [("GJ000001", (0xF0000,), 8, 4, 2)],
                ["GJ000001"],
                self.out,
                sha(self.old),
            )
        with self.assertRaisesRegex(ValueError, "Previous proof changed"):
            sheets.previous(
                self.old, self.faces, self.specs, ["MJ000001"], self.out, sha(self.new)
            )

    def test_same_font_has_no_new_figures(self):
        s = changes.audit(
            self.new, self.faces, self.specs, {}, self.out, review_round=True
        )
        self.assertEqual((s["compared"], s["changed"], s["figures"]), (6, 0, []))

    def test_reassigned_sequence_or_mismatched_registry_stops_comparison(self):
        with self.assertRaisesRegex(ValueError, "reassigned baseline"):
            changes.audit(
                self.old,
                self.read(self.save("moved", {"move": True})),
                self.specs,
                {},
                self.out,
            )
        self.specs[0] = (*self.specs[0][:-1], 2)
        with self.assertRaisesRegex(ValueError, "Inconsistent inventory"):
            changes.audit(self.old, self.faces, self.specs, {}, self.out)

    def test_cache_hits_are_per_figure_and_reference(self):
        def signatures(path, ipa="a"):
            refs = {
                k: (None, 0, ipa if k == "ipa" else k)
                for k in ("ipa", "km", "kg", "ac")
            }
            return cache.signatures(self.read(path) | refs, self.specs)

        old = signatures(self.old)
        new = signatures(self.new)
        # Unhinted horizontal rasters are unchanged by a vertical advance.
        self.assertEqual((old == new).tolist(), [False, True])
        self.assertEqual((new == signatures(self.new, "b")).tolist(), [False, True])
        m = np.ones((2, 8), dtype=np.float32)
        path = self.out / "measurements.npz"
        cache.write(path, old, m)
        got = np.zeros_like(m)
        self.assertEqual(cache.read(path, new, got).tolist(), [False, True])
        self.assertEqual(got.sum(axis=1).tolist(), [0, 8])
        with self.assertRaisesRegex(ValueError, "Invalid structural cache"):
            cache.read(path, new, got[:, :4])


class Figures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = fc.forms()

    def test_figure_before_default_and_no_ivs_fallback(self):
        item = self.items["MJ006373"]
        cp, vs = item.codes
        self.assertEqual((cp, vs), (0x4E42, 0xE0102))
        self.assertEqual(fc.resolve(item, {}, {(cp,): 4}), (None, "missing"))
        self.assertEqual(fc.resolve(item, {item.figure: 8}, {(cp,): 4}), (8, "post"))
        self.assertEqual(fc.resolve(item, {}, {item.codes: 8}), (8, "UVS"))
        self.assertEqual(
            fc.resolve(item, {item.figure: 8}, {item.codes: 9}), (None, "conflict")
        )

    def test_feedback_has_local_checks(self):
        for n in (121, 125, 131, 136, 177, 201, 6373, 31204):
            self.assertTrue(self.items[f"MJ{n:06}"].probe)
        for n, expected in {
            529: "robe-right-box",
            548: "leg-hall-hook",
            772: "cap-80-120-vertical",
            1039: "grass-canopy-cross",
            1311: "thread-72-128-stem",
        }.items():
            probes = fc.probes(self.items[f"MJ{n:06}"].probe)
            self.assertIn(expected, probes)
            self.assertGreaterEqual(len(probes), 2)
        self.assertIn("leg-under-hook", fc.probes(self.items["MJ000772"].probe))
        pair = fc.probes(self.items["MJ046217"].probe)
        self.assertEqual(sum(k.startswith("boat-") for k in pair), 2)
        self.assertIn("cap-72-120-vertical", pair)

    def test_one_inconclusive_or_different_stroke_prevents_match(self):
        item = self.items["MJ000772"]
        a = ("vertical", "vertical")
        b = (None, "hook")
        with patch.object(fc, "observation", side_effect=[a, b, a]):
            self.assertEqual(fc.measure(item, None)[1], "uncertain")
        with patch.object(fc, "observation", side_effect=[a, b, ("dot", "vertical")]):
            self.assertEqual(fc.measure(item, None)[1], "check")

    def test_ledger_keys_do_not_cross_figures(self):
        label = "MJ006373"
        item = self.items[label]
        pair = {label: item}
        spec = [(label, item.codes, 8, 5, 6)]
        records = {label: ("U+4E42 U+E0102", "seen", "a")}
        for stamp, state in [("a", "seen"), ("b", "recheck")]:
            row = reviews.reconcile(spec, {0: stamp}, records, pair)[label]
            self.assertEqual(row, [state, item.component, item.expected, item.probe])
        with self.assertRaisesRegex(ValueError, "Changed figure sequence"):
            reviews.reconcile([(label, (0x4E42,), 8, 5, 6)], {0: "a"}, records, pair)
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            reviews.reconcile([], {}, {}, pair)
        self.assertTrue(
            reviews.read().keys() >= {label, "MJ000529", "MJ000772", "MJ031204"}
        )


class Routes(unittest.TestCase):
    def test_chained_substitutions_and_unencoded_components(self):
        book = inputs.Inventory("ipa", list("012345"), {(0x304B,): 1, (0x3099,): 2})
        book.add_rules(
            {str(i): i for i in range(6)},
            [
                ("vert", ("3",), "4"),
                ("ccmp", ("1", "2"), "3"),
                ("ccmp", ("0", "2"), "5"),
            ],
        )
        self.assertEqual(book.features[((0x304B, 0x3099), "ccmp+vert")], [4])
        self.assertEqual(book.unreachable, {5: [("ccmp", (0, 2))]})
        self.assertTrue(all(5 not in v for v in book.features.values()))

    def test_no_alignment_by_gid_and_no_missing_gid_zero(self):
        books = {
            face: inputs.Inventory(face, ["missing", "unmapped", "space"], {(32,): 2})
            for face in ("ipa", "km", "om", "og")
        }
        rows = list(inputs.aligned(books))
        self.assertEqual(len([k for k, tag, _, _ in rows if k == (32,) and not tag]), 2)
        orphans = [slots for _, tag, _, slots in rows if tag == "gid"]
        self.assertEqual(len(orphans), 8)
        self.assertEqual(
            {v for slots in orphans for v in slots if v >= 0},
            {inputs.token(f, i) for f in books for i in (0, 1)},
        )
        self.assertTrue(all(sum(v >= 0 for v in slots) == 1 for slots in orphans))


if __name__ == "__main__":
    unittest.main()
