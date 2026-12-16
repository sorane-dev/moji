"""Tests for the one-draft and family-wide paths. No external files."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import review_part as r

A = "99:0:0:4:5:199:190:u8a01-01"
B = "99:12:7:12:1:199:200:u5203-02:0:13:9"
C = B.replace("u5203-02", "u5203-g02")
X = "mincho_confused"


class DraftTest(unittest.TestCase):
    def test_single_line(self):
        refs, meta = r.draft_pair(A + "$\n" + B, A + "$" + C.replace(":199:", ":196:"))
        self.assertEqual(refs, ("u5203-02", "u5203-g02"))
        self.assertTrue(meta["frameChanged"])
        self.assertEqual(meta["line"], 2)
        data = r.profile(*refs)
        self.assertEqual(data["profiles"][data["default_profile"]]["rules"], [])
        self.assertEqual(
            data["profiles"]["what-if"]["rules"][0],
            {
                "source": "u5203-02",
                "target": "u5203-g02",
                "selector": {"kind": "latest_only"},
            },
        )

    def test_revision(self):
        _, meta = r.draft_pair(A + "$" + B, A + "@3$" + B)
        self.assertFalse(meta["frameChanged"])
        rule = r.profile("u8a01-01@3", "u8a01-01@10")["profiles"]["what-if"]["rules"][0]
        self.assertEqual(rule["source"], "u8a01-01")
        self.assertEqual(rule["selector"], {"kind": "exact", "version": 3})
        self.assertEqual(rule["target"], "u8a01-01@10")

    def test_does_not_infer_changes_to_neighbor_or_stretch(self):
        for bad in (
            C.replace("12", "6"),
            C[:-1] + "5",
            "$" + C,
            "",
            B,
            C.replace("99:", "1:"),
            C.replace("g02", "g02@0"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                r.draft_pair(B, bad)
        with self.assertRaises(ValueError):
            r.draft_pair(A + "$" + B, A + "@3$" + C)

    def test_version_limits(self):
        for key in (
            "",
            "@1",
            "foo@",
            "foo@0",
            "foo@100@5",
            "foo@-2",
            "a@4294967296",
            "a:0",
            "../file",
            "a$b",
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                r.parse(key)

    def test_snapshot_identity(self):
        note = {
            "kind": "moji-part-review-v1",
            "review_only": True,
            "dump": "aa",
            "before": B,
            "after": C,
        }
        self.assertEqual(r.proposal(note, "aa")[0][1], "u5203-g02")
        with self.assertRaises(ValueError):
            r.proposal(note, "bb")
        note["review_only"] = 1
        with self.assertRaises(ValueError):
            r.proposal(note, "aa")


def row(flag=False, margin=0.2):
    return {
        "names": ["jmx", "jmy"],
        "gids": [1, 2],
        "flags": [X] if flag else [],
        "reference": "0.5",
        "margin": margin,
        "mincho": 0.5,
        "gothic": 0.4,
    }


class ProfileTest(unittest.TestCase):
    def test_aggregate_tie_does_not_cancel_new_mistake(self):
        a = ("U+4E00", "base", "U+E0101")
        b = ("U+4E00", "base", "U+E0102")
        original = {a: row(), b: row(True, -0.02)}
        trial = {b: row(), a: row(True, -0.03)}
        pairs, counts = r.compare(original, trial, {"jmy"})
        self.assertEqual(pairs[0]["added"], [X])
        self.assertEqual(pairs[1]["removed"], [X])
        self.assertEqual(
            counts, {"lower": 1, "higher": 1, "added_" + X: 1, "removed_" + X: 1}
        )

    def test_inventory_and_scope(self):
        src = {("u", "a", "b"): row()}
        for variant in (
            {},
            {("u", "a", "b"): dict(row(), reference="0.2")},
            {("u", "a", "b"): dict(row(), gids=[0, 2])},
            {("u", "a", "b"): row(True)},
        ):
            with self.assertRaises(ValueError):
                r.compare(src, variant, set())

    def test_exact_pin_no_fallback(self):
        info = {
            "profile": "what-if",
            "diagnostics": [],
            "affected_glyph_count": 1,
            "total_substitution_hits": 1,
            "affected_glyphs": [
                {
                    "glyph_name": "x",
                    "events": [
                        {
                            "requested_ref": "a@2",
                            "source_resolved_key": "a@2",
                            "target_ref": "a@1",
                            "target_resolved_key": "a@1",
                        }
                    ],
                }
            ],
        }
        self.assertEqual(r.inspected(info, "a@2", "a@1"), {"x"})
        t = deepcopy(info)
        t["affected_glyphs"][0]["events"][0]["target_resolved_key"] = "a"
        with self.assertRaises(ValueError):
            r.inspected(t, "a@2", "a@1")
        for edit in [
            {"diagnostics": [1]},
            {"total_substitution_hits": 3},
            {"affected_glyphs": []},
        ]:
            with self.assertRaises(ValueError):
                r.inspected(dict(info, **edit), "a@2", "a@1")

    def test_no_hits_does_not_claim_success(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            r.save(
                path / "parents.json",
                {
                    "profile": "what-if",
                    "diagnostics": [],
                    "affected_glyph_count": 0,
                    "total_glyphs_checked": 90,
                    "total_substitution_hits": 0,
                    "affected_glyphs": [],
                },
            )
            self.assertEqual(r.review(path, "a", "b")["verdict"], "no-match")

    def test_flags_are_from_table_even_for_rounded_margins(self):
        self.assertTrue(r.bool_field({"test": "true"}, "test"))
        with self.assertRaises(ValueError):
            r.bool_field({"test": "1"}, "test")


if __name__ == "__main__":
    unittest.main()
