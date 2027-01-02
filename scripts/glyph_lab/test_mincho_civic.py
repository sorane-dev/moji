"""Civic QA uses small synthetic outlines, never the production sources in CI."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_mincho_kana as kana
import numpy as np
from noto_bunsen import supplements
from noto_bunsen.components import (
    deconstructor,
    font,
    gj_archive,
    gj_balance,
    gj_eval,
    gj_review,
    gj_signs,
    gj_team,
    records,
)
from noto_bunsen.mincho.civic import SIZES, TOTAL, base, subset, target
from noto_parts import HASHES, sha


def square(width=900):
    return deconstructor.glyph(
        [
            [
                ((x, y), 1)
                for x, y in [(100, 100), (100, 1000), (width, 1000), (width, 100)]
            ]
        ]
    )


def sample(i):
    key = f"GJ{i:06}"
    cp = 0x100010 + i
    row = {
        "id": key,
        "seq": f"U+{cp:X}",
        "gid": 200 + i,
        "proof_gid": i,
        "recipe": [
            {"cid": "cid00123", "x": "-3", "y": "0"},
            {"cid": "cid00456", "x": "3", "y": "0"},
        ],
        "axis": "⿰",
        "state": "candidate",
        "warnings": [],
        "nearest": key,
    }
    row["signature"] = gj_archive.signature(row, square())
    return key, row


class Reading(unittest.TestCase):
    def test_spacing_and_whole(self):
        for gap, good in ((5, False), (6, True), (27, True), (28, False)):
            self.assertEqual(gj_eval.spaced(gap), good)
        k, r = sample(1)
        r.update(whole=800, scores=[100, 22001], gap=30)
        near = [
            SimpleNamespace(char=k, score=800),
            SimpleNamespace(char="other", score=1000),
        ]
        gj_eval.classify(r, near)
        self.assertEqual(r["warnings"], ["margin", "side", "spacing"])
        near[0].char = "other"
        r["warnings"] = []
        gj_eval.classify(r, near)
        self.assertIn("confusion", r["warnings"])
        near[0].char = k
        r.update(gap=13, scores=[1, 22000], warnings=[], whole=799)
        with self.assertRaisesRegex(ValueError, "score mismatch"):
            gj_eval.classify(r, near)
        near[0].score = 799
        r["warnings"] = []
        gj_eval.classify(r, near)
        self.assertEqual(r["warnings"], [])

    def test_placement_is_symmetric_and_preserves_donors(self):
        _, r = sample(1)
        r["gap"] = 11
        self.assertEqual(gj_balance.shifts(r)[0], 6)
        for axis, expected in (
            ("⿰", [("-12", "0"), ("12", "0")]),
            ("⿱", [("0", "12"), ("0", "-12")]),
        ):
            result = gj_balance.translate(dict(r, axis=axis), 12)
            self.assertEqual([(p["x"], p["y"]) for p in result], expected)
            self.assertEqual(
                [p["cid"] for p in result], [p["cid"] for p in r["recipe"]]
            )
        self.assertEqual(gj_balance.movement(r), 3)

    def test_distinguish_yellow(self):
        image = np.zeros((168, 168), np.uint8)
        image[40:65, 66:94] = 255
        image[44:61, 70:90] = 0
        image[84:116, 58:102] = 255
        for y in (88, 102):
            for x in (62, 82):
                image[y : y + 10, x : x + 16] = 0
        joined = image.copy()
        joined[61:65, 48:110] = 255
        joined[65:84, 78:82] = 255
        self.assertEqual(gj_signs.yellow(image), (80, 88, "separate"))
        self.assertEqual(gj_signs.yellow(joined), (80, 88, "joined"))
        self.assertIn(
            ("yellow-80-88", "separate", "joined"),
            list(gj_signs.changes(image, joined)),
        )

    def test_signatures_bind_figure_plan_and_drawing(self):
        k, r = sample(1)
        for delta in (
            {"id": "other"},
            {"seq": "other"},
            {"axis": "⿱"},
            {"post": 3},
            {"recipe": []},
            {"patch": {"label": "止め"}},
        ):
            self.assertNotEqual(
                r["signature"], gj_archive.signature(r | delta, square())
            )
        self.assertNotEqual(r["signature"], gj_archive.signature(r, square(901)))
        self.assertEqual(
            base.revision("a", {k: r}), base.revision("a", {k: r | {"state": "flag"}})
        )
        self.assertNotEqual(base.revision("a", {k: r}), base.revision("a", {}))


class Sheets(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.rows = dict(sample(i) for i in range(1, 6))
        self.keys = list(self.rows)
        self.rows[self.keys[-1]].update(state="flag", warnings=["side"])
        self.sheet = self.write("base.tsv", [(1, "採用", ""), (2, "採用", "旧")])
        self.base = gj_archive.decisions(self.sheet, self.rows)

    def write(self, filename, decisions):
        rows = []
        for i, choice, memo in decisions:
            k = self.keys[i - 1]
            r = self.rows[k]
            rows.append((k, r["seq"], r["signature"], choice, memo))
        path = self.path / filename
        records.table(path, gj_archive.FIELDS, rows)
        return path

    def test_proof_round_trip(self):
        key, r = sample(1)
        entries = {
            key: {
                "sequence": r["seq"],
                "inputs": [(0x100011,)],
                "sample": "other",
                "gid": r["gid"],
            }
        }
        for stale in (False, True):
            folder = self.path / str(stale)
            with records.destination(folder, "gj-refine") as (out, meta):
                meta.update(
                    font=HASHES["Serif"],
                    reference=supplements.DIGESTS[supplements.ADMIN],
                    drawn=1,
                    total=1,
                )
                records.lines(out / "figures.jsonl", [r])
                font.write_subset(
                    out,
                    out,
                    entries,
                    {key: SimpleNamespace(glyph=square(901 if stale else 900))},
                    with_licenses=False,
                )
            if stale:
                with self.assertRaisesRegex(ValueError, "Stale"):
                    gj_archive.read(folder, entries)
                continue
            self.assertEqual(gj_archive.read(folder, entries), {key: r})
            entries[key]["gid"] = 2
            with self.assertRaisesRegex(ValueError, "identity"):
                gj_archive.read(folder, entries)
            entries[key]["gid"] = r["gid"]
            (folder / "figures.jsonl").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Changed report"):
                gj_archive.read(folder, entries)

    def test_stale_duplicate_or_unsafe_vote(self):
        for changes in (
            {"seq": "X"},
            {"signature": "bad"},
            {"nearest": "other"},
            {"warnings": ["side"]},
            {"state": "flag"},
        ):
            k = self.keys[0]
            with self.assertRaises(ValueError):
                gj_archive.decisions(
                    self.sheet, self.rows | {k: self.rows[k] | changes}
                )
        for values in ([(1, "保留", "")] * 2, [(1, "OK", "")], [(5, "採用", "")]):
            with self.assertRaises(ValueError):
                gj_archive.decisions(self.write("bad.tsv", values), self.rows)

    def test_merge_only_updates_changed_decisions(self):
        a = self.write("a.tsv", [(1, "採用", ""), (2, "要修正", '左の"点"')])
        b = self.write(
            "b.tsv", [(1, "原字維持", ""), (2, "採用", "旧"), (5, "保留", "")]
        )
        merged, n = gj_team.combine(self.rows, self.base, [b, a, a])
        self.assertEqual(n, 3)
        self.assertEqual((merged, n), gj_team.combine(self.rows, self.base, [a, b]))
        self.assertEqual(
            [merged[k]["decision"] for k in sorted(merged)],
            ["原字維持", "要修正", "保留"],
        )
        self.assertEqual(merged[self.keys[1]]["memo"], '左の"点"')
        self.assertEqual(len(self.base), 2)
        for choice in ("採用", "要修正"):
            c = self.write("c.tsv", [(2, choice, "右")])
            with self.assertRaisesRegex(ValueError, "GJ000002"):
                gj_team.combine(self.rows, self.base, [a, c])
        for memo in ("a\nb", "a\tb", "字" * 1001):
            with self.assertRaisesRegex(ValueError, "memo"):
                gj_team.combine(
                    self.rows, self.base, [self.write("c.tsv", [(2, "保留", memo)])]
                )

    def test_assignments(self):
        rows = dict(reversed(self.rows.items()))
        rows["GJ000000"] = {"state": "cursive"}
        for n in (0, 6):
            with self.assertRaises(ValueError):
                gj_team.assignments(rows, n)
        groups = gj_team.assignments(rows, 2)
        self.assertEqual(groups, {"part-01": self.keys[:3], "part-02": self.keys[3:]})
        proof = self.path / "proof"
        proof.mkdir()
        (proof / "summary.json").write_text("{}")
        review = self.path / "review"
        with records.destination(review, "gj-review") as (out, meta):
            gj_team.distribute(out, rows, groups)
            meta.update(
                groups=2,
                proof=sha(proof / "summary.json"),
                decision_sheet=sha(self.sheet),
            )
        scope = gj_team.validate(review, rows, proof, self.sheet)
        tag = sha(self.sheet)[:12] + ".tsv"
        initial = [(1, "要修正", ""), (2, "採用", "旧")]
        good = self.write("part-01-" + tag, initial)
        self.assertEqual(gj_team.combine(rows, self.base, [good], scope)[1], 1)
        for name, items in (
            ("part-02-" + tag, initial),
            ("other", initial),
            (good.name, initial[:1]),
            (good.name, initial + [(5, "保留", "")]),
        ):
            with self.assertRaises(ValueError):
                gj_team.combine(rows, self.base, [self.write(name, items)], scope)
        with self.assertRaises(ValueError):
            gj_team.validate(review, rows, proof, good)
        (review / "assignments/part-02.tsv").write_text("")
        with self.assertRaises(ValueError):
            gj_team.validate(review, rows, proof, self.sheet)

    def test_command_does_not_overwrite_or_publish_partial_decisions(self):
        dest = self.path / "merge"
        proof = self.path / "proof"
        proof.mkdir()
        (proof / "summary.json").write_text("{}")
        a = self.write("a.tsv", [(1, "保留", "")])
        b = self.write("b.tsv", [(1, "要修正", "")])
        args = SimpleNamespace(
            base=self.sheet,
            sheets=[a, b],
            reference=None,
            proof=proof,
            dest=dest,
            assignments=None,
        )
        with (
            patch.object(gj_team.gj_match, "registry", return_value=self.rows),
            patch.object(gj_archive, "read", return_value=self.rows),
        ):
            with self.assertRaisesRegex(ValueError, "GJ000001"):
                gj_team.run(args)
            self.assertFalse(dest.exists())
            args.sheets = [a]
            gj_team.run(args)
            self.assertEqual(records.report(dest, "gj-merge")["changed"], 1)
            with self.assertRaisesRegex(ValueError, "new directory"):
                gj_team.run(args)
            self.assertEqual(
                gj_archive.decisions(dest / "gj-merged.tsv", self.rows)[self.keys[0]][
                    "decision"
                ],
                "保留",
            )


class HistoricalKana(unittest.TestCase):
    def test_duplicate_has_to_be_a_recorded_merger(self):
        ipa = SimpleNamespace(
            getBestCmap=lambda: {0x1B022: "mj090053"},
            getReverseGlyphMap=lambda: {
                "mj090028": 11,
                "mj090053": 12,
                "mj090028_3099": 21,
                "mj090053_3099": 22,
            },
        )
        current = {"MJ090028": 0x1B022}
        merged = {"MJ090053": "MJ090028"}
        with self.assertRaisesRegex(ValueError, "Unexplained"):
            kana.historical(ipa, current, {})
        with patch.object(kana, "drawing", side_effect=lambda _font, gid: gid // 10):
            self.assertEqual(
                kana.historical(ipa, current, merged),
                [
                    ("MJ090028", "U+1B022", "mj090028", 11, "mj090053", 12),
                    (
                        "MJ090028",
                        "U+1B022 U+3099",
                        "mj090028_3099",
                        21,
                        "mj090053_3099",
                        22,
                    ),
                ],
            )
        with (
            patch.object(kana, "drawing", side_effect=lambda _font, gid: gid == 22),
            self.assertRaisesRegex(ValueError, "mj090028_3099"),
        ):
            kana.historical(ipa, current, merged)

    def test_compare_clusters_and_positions_within_the_pilot(self):
        def trace(font, seq, direction):
            return ((font, 0, 1, 2, 3, 4),)

        key = "MJ090028"
        inputs, slots = (
            {key: 0x1B022},
            {key: {"sequence": "U+1B022", "gid": "17", "off5_gid": "17"}},
        )
        with patch.object(kana, "shape", side_effect=trace):
            log, _ = kana.routes([13, 17, 17, 17], inputs, slots, {"U+1B022": 13})
            self.assertEqual(len(log), 6)
            self.assertEqual({r[2] for r in log}, {"ltr", "ttb"})
            with self.assertRaisesRegex(ValueError, "Unexpected alias"):
                kana.routes([13, 17, 17, 17], inputs, slots, {"U+1B022": 12})
            with self.assertRaisesRegex(ValueError, "shaping"):
                kana.routes([13, 17, 17, 0], inputs, slots, {})

        def offset(font, seq, direction):
            changed = font == "off" and seq[-1] == 0x3099 and direction == "ttb"
            return ((17, 0, 1, 2, 3, int(changed)),)

        with (
            patch.object(kana, "shape", side_effect=offset),
            self.assertRaisesRegex(ValueError, "3099 ttb"),
        ):
            kana.routes(["ipa", "base", "civic", "off"], inputs, slots, {})


class SingleFace(unittest.TestCase):
    def test_all_gids_including_the_16_bit_boundary(self):
        slots = [{target(i, g) for g in range(n)} for i, n in enumerate(SIZES)]
        self.assertEqual(slots[0] & slots[1], {0, 1})
        self.assertEqual(slots[0] | slots[1], set(range(TOTAL)))
        self.assertEqual([target(1, i) for i in (100, 101, 102)], [65534, 65535, 65536])
        self.assertEqual(target(1, SIZES[1] - 1), 74855)
        for pair in ((0, -1), (0, SIZES[0]), (1, SIZES[1]), (2, 0)):
            with self.assertRaises(ValueError):
                target(*pair)

    def test_document_preserves_variation_sequences(self):
        entries = {"MJ000001": {"sequence": "U+4E00 U+E0101"}}
        pieces = subset.inputs("A\t\nB", ["MJ000001"], entries)
        self.assertEqual(pieces, ["A", "B", "一\U000e0101"])
        ft = SimpleNamespace(
            get_nominal_glyph=lambda cp: 12,
            get_variation_glyph=lambda cp, vs: 7 if vs == 0xE0101 else None,
        )
        values, keys = subset.codes(ft, pieces)
        self.assertIn(0xE0101, values)
        self.assertEqual(keys[(0x4E00, 0xE0101)], 7)
        for piece in ("\ufe00", "A\ufe00", "A\U000e0101\U000e0101"):
            with self.assertRaises(ValueError):
                subset.codes(ft, [piece])
        with self.assertRaises(ValueError):
            subset.inputs("", ["MJ1"], entries)

    def test_tile_deduplication(self):
        with tempfile.TemporaryDirectory() as folder:
            tiles = gj_review.Images(Path(folder))
            mask = np.zeros((gj_review.SIZE, gj_review.SIZE), np.uint8)
            with self.assertRaises(ValueError):
                tiles.add(mask)
            mask[0, 0] = 255
            self.assertEqual(tiles.add(mask), tiles.add(mask.copy()))
            mask[1, 1] = 255
            self.assertEqual(tiles.add(mask), 1)
            tiles.flush()
            self.assertTrue((Path(folder) / "tiles/0.png").is_file())


if __name__ == "__main__":
    unittest.main()
