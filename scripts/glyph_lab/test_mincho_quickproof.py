"""Offline checks on proof selection, component scans and incremental reuse."""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
from noto_bunsen.figure_checks import Form
from noto_bunsen.mincho import find_parts, regional
from noto_bunsen.mincho.inspection import measurements
from noto_bunsen.mincho.quickproof import draft, scope, sheet
from noto_bunsen.mincho.quickproof.__main__ import arguments, needs_review

MJ = "MJ000001"
NEXT = "MJ000002"
GJ = "GJ000001"
FIRST = (0x4100,)
SECOND = (0x4100, 0xE0100)


class Proof(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.src = self.root / "data.tsv"
        self.item = Form(MJ, FIRST, "衣偏・頭の縦画", "e", "left-post")

    def write(self, text):
        self.src.write_text(text, encoding="utf8")
        return self.src

    def test_paste_and_reuse_review_numbers_only(self):
        f = self.write(
            "\ufeff番号\t判定\tOFL GID\tメモ\nMJ000001\t\t77\t点\nMJ000001\tOK\t12\t\n"
        )
        self.assertEqual(scope.figure_list(f), [MJ])
        args = arguments(
            ["before", "reg", "ipa", "out", "--inputs", "files", "--list", str(f)]
        )
        self.assertEqual(args.figure, [MJ])
        self.assertEqual(
            scope.figure_list(self.write("figure\tstatus\nGJ000001\tmatch\n")), [GJ]
        )
        for data in (
            "figure\nMJ2\n",
            "番号\tfigure\nMJ000001\tMJ000002\n",
            "番号\n",
            "figure\nMJ000002\tx\n",
        ):
            with self.assertRaises(ValueError):
                scope.figure_list(self.write(data))

    def test_slot_and_input_are_part_of_registry_identity(self):
        roster = "id\tsequence\tgid\nMJ000001\tU+4100\t24\n"
        identity = hashlib.sha256(roster.split("\n", 1)[1].encode()).hexdigest()
        with patch.object(scope, "REGISTRY", identity):
            self.assertEqual(
                scope.registry(self.write(roster), {MJ: self.item})[MJ].gid, 24
            )
            for text in (
                roster.replace("24", "20"),
                roster.replace("4100", "4101"),
                roster + roster.split("\n", 1)[1],
            ):
                with self.assertRaises(ValueError):
                    scope.registry(self.write(text), {MJ: self.item})

    def test_use_exact_component_name_and_group_within_face(self):
        entries = {
            MJ: scope.Entry(self.item, 24),
            NEXT: scope.Entry(Form(NEXT, SECOND, "別", ""), 4),
            GJ: scope.Entry(Form(GJ, FIRST, "別", ""), 2),
        }
        self.assertEqual(scope.select(entries, [], ["衣偏"]), {MJ})
        with self.assertRaises(ValueError):
            scope.select(entries, [], ["衣"])
        self.assertEqual(scope.variants(entries, {MJ}), [[MJ, NEXT]])
        self.assertEqual(scope.variants(entries, {GJ}), [])

    def test_change_outside_selection_goes_first(self):
        flags = {"changed": True, "outside": True, "sibling": True, "control": False}
        self.assertEqual(scope.priority("match", "match", "match", **flags), "spill")
        flags["outside"] = False
        self.assertEqual(scope.priority("match", "match", "match", **flags), "other")
        self.assertEqual(
            scope.priority("match", "uncertain", "match", **flags), "inspect"
        )
        flags["control"] = True
        self.assertEqual(
            scope.priority("match", "control", "match", **flags), "control"
        )
        row = SimpleNamespace(
            group="U+4100", tables="vmtx", priority="spill", old="match", new="match"
        )
        self.assertEqual(
            sheet.tags(row), ["all", "variants", "changed", "urgent", "other"]
        )
        for update in (
            {"unmapped": 1},
            {"not_rebuilt": [MJ]},
            {"queues": {"spill": 1}},
            {"queues": {"inspect": 1}},
        ):
            self.assertTrue(needs_review({"unmapped": 0, "queues": {}} | update))
        self.assertFalse(needs_review({"unmapped": 0, "queues": {"other": 1}}))

    def test_mask_colors(self):
        x = np.array([[255, 0, 255, 0]], dtype=np.uint8)
        y = np.array([[0, 255, 255, 0]], dtype=np.uint8)
        self.assertEqual(
            sheet.overlay(x, y).tolist(),
            [[[13, 81, 210], [188, 108, 0], [39, 39, 39], [255, 255, 255]]],
        )

    def test_draft_index_and_fallback(self):
        idx = {("detail", FIRST): "prior"}
        regional.write_index(self.src, idx)
        self.assertEqual(draft.read_index(self.src), idx)
        copies = self.src.read_text(encoding="utf8").splitlines()
        self.write("\n".join([*copies, copies[-1]]))
        with self.assertRaises(ValueError):
            draft.read_index(self.src)
        rows = [((FIRST, SECOND), FIRST, {"region": "detail"})]
        fake = [("new", "detail", FIRST, "caption", None)]
        with patch.object(regional, "drawings", side_effect=[[], fake]) as draw:
            selected, _, index, full = draft.resolve(
                None, None, rows, {SECOND}, set(), idx
            )
            self.assertEqual(draw.call_count, 2)
            self.assertEqual(selected, rows)
            self.assertTrue(full)
            self.assertEqual(index, {("detail", FIRST): "new"})
        with (
            patch.object(
                regional,
                "drawings",
                return_value=[("prior", "detail", SECOND, "moved", None)],
            ),
            self.assertRaises(ValueError),
        ):
            draft.resolve(None, None, rows, set(), {"prior"}, idx)

    def test_signatures_include_metrics_and_probe(self):
        base = (b"ab", (1000, 0), (1000, -3))
        dig = draft.signature(base)
        for altered in (
            (b"abc", *base[1:]),
            (b"ab", (1001, 0), base[2]),
            (b"ab", base[1], (1000, -4)),
        ):
            self.assertNotEqual(draft.signature(altered), dig)
        token = measurements.signature(self.item, dig)
        for form in (
            replace(self.item, probe="left-bars"),
            replace(self.item, codes=SECOND),
            replace(self.item, component="示偏"),
        ):
            self.assertNotEqual(token, measurements.signature(form, dig))
        values = {token: [["vertical", "match"], ["dot", "check"]]}
        measurements.write(self.src, values)
        self.assertEqual(measurements.read(self.src), values)
        self.src.write_bytes(self.src.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            measurements.read(self.src)
        self.assertEqual(measurements.decision(*values[token]), "check")

    def test_population_does_not_decide_desired_shape(self):
        file = self.write(
            "# local example\nU+4100\t䄀\t^⿰示火$(J)\t^⿰礻火$(G)\nU+4101\t䄁\t^⿰示火$\n"
        )
        parts = find_parts.populations(file, ["⿰礻", "⿰示"])
        self.assertEqual(parts[0x4100], {"⿰礻", "⿰示"})
        self.assertEqual(parts[0x4101], {"⿰示"})
        with self.assertRaises(ValueError):
            find_parts.populations(file, ["⿰衤"])
        states = {
            ("a", "a", "b"): "candidate",
            ("a", "b", "b"): "split",
            ("a", None, "b"): "inspect",
            ("a", "a", "a"): "same",
            ("a", "b", None): "uncertain",
            (None, "b", "a"): "uncertain",
        }
        for values, want in states.items():
            self.assertEqual(find_parts.classify(*values), want)


if __name__ == "__main__":
    unittest.main()
