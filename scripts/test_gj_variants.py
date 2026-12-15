import unittest
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from gj_reuse import selected
from gj_variants import (
    check_parents,
    competitors,
    dominance,
    improvements,
    noisy_trials,
    regions,
    stages,
    targets,
)


def hit(name, *indices):
    return {"name": name, "indices": list(indices)}


class VariantTests(unittest.TestCase):
    def setUp(self):
        self.a = hit("u76ee-j", 1, 2, 3, 4, 5, 6)
        self.b = hit("u76ee-02", 1, 2, 3, 4, 5, 6)
        self.long = hit("u8c9d-01", 1, 2, 3, 4, 5, 6, 7, 8)
        self.plan = {
            "id": "id",
            "hits": [self.b, self.a, self.long],
            "choices": {"box": self.b},
        }

    def test_groups_do_not_depend_on_a_bounding_range(self):
        far = hit("x", 7, 8, 9)
        other = hit("z", 0, 10, 11)
        self.assertEqual(
            list(regions([self.a, far, other, self.long])),
            [[self.a, far, self.long], [other]],
        )
        self.assertEqual(list(regions([other, self.a])), [[other], [self.a]])

    def test_existing_then_other_shape_then_competitor(self):
        original = {self.a["name"]}
        first = targets(stages([self.plan], original, None))
        self.assertEqual(first["id"], {(1, "u76ee-j")})
        self.assertEqual(
            targets(stages([self.plan], original, defaultdict(set)))["id"],
            {(1, "u76ee-02")},
        )
        extra = targets(stages([self.plan], original, first))
        self.assertFalse(extra["id"])
        self.assertEqual(
            targets(improvements([self.plan], first, extra, first))["id"],
            {(1, "u76ee-02")},
        )
        self.assertEqual(
            targets(competitors([self.plan], first))["id"], {(1, "u8c9d-01")}
        )

    def test_no_reordering_for_gapped_or_unresolved_selection(self):
        for h in [None, hit("x", 0, 2, 3)]:
            self.plan["choices"]["box"] = h
            self.assertFalse(list(stages([self.plan], set(), None)))

    def test_noisy_audit_distinguishes_repeated_names_and_positions(self):
        h = dict(self.a, joint=True, seed="seed")
        gap = dict(h, indices=[1, 2, 3, 4, 5, 7])
        plan = {"id": "a", "choices": {"box": h}, "hits": [h, gap, self.b]}
        trial = {
            "trial": {
                "first": 1,
                "count": 6,
                "seed": "seed",
                "arm": "fit",
                "fit": "saved",
            },
            "fit": {"iou": 0.9, "high": 0.75, "small": 0.8},
            "issues": ["high"],
        }
        card = {
            "balanced": "quality",
            "trials": [trial],
            "base": dict.fromkeys(["iou", "high", "small"], 0.8),
        }
        measured, skipped = noisy_trials([plan], {"a": card})
        self.assertTrue(measured["chosen"])
        self.assertFalse(measured["proposed"])
        self.assertEqual(measured["issues"], "high")
        self.assertAlmostEqual(measured["delta_high"], -0.05)
        self.assertEqual(skipped["arm"], "not_rendered")
        self.assertTrue(skipped["gapped"])

    def test_challenger_compared_to_actual_incumbent(self):
        def trial(name, gain):
            return {
                "trial": {"name": name, "first": 1, "count": 6, "rms": 0},
                "score": gain,
                "issues": [],
                "fit": {"id": name},
            }

        for issues, gain, rejected in [
            ([], 1, True),
            (["small"], 2, True),
            ([], 2, False),
        ]:
            a, b = trial("u76ee-j", 1), trial("u76ee-02", gain)
            with patch("gj_variants.reuse.regressions", return_value=issues) as check:
                dominance({"id": {"trials": [a, b]}}, {"id": {(1, "u76ee-02")}})
            check.assert_called_once_with(b["fit"], a["fit"])
            self.assertEqual(bool(b["issues"]), rejected)

    def test_single_outlier_only_blocks_a_smaller_proposal(self):
        trial = {"trial": {"first": 1, "count": 6}}
        cards = {
            "a": {"balanced": "candidate", "choices": [trial], "job": {"id": "a"}},
            "b": {"balanced": "candidate", "choices": [trial], "job": {"id": "b"}},
            "c": {"balanced": "quality", "choices": []},
        }
        parent = {"name": "u8c9d-04", "total": 18, "point": 17}
        with TemporaryDirectory() as out, patch("gj_variants.reuse.run") as run:
            args = SimpleNamespace(out=Path(out))
            run.return_value = [
                {"id": "a", "parents": [parent]},
                {"id": "b", "parents": []},
            ]
            self.assertEqual(check_parents(args, cards), {"checked": 2, "held": 1})
            run.assert_called_once_with(
                args,
                "parents",
                [{"id": "a", "region": [1, 6]}, {"id": "b", "region": [1, 6]}],
            )
        self.assertEqual(cards["a"]["balanced"], "boundary")
        self.assertEqual(cards["a"]["parents"], [parent])
        self.assertEqual(cards["a"]["choices"], [trial])
        self.assertEqual(cards["b"]["balanced"], "candidate")
        self.assertEqual(selected(cards), [trial])
