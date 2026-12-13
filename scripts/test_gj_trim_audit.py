"""Verify pairing, error accounting and weighting of trim comparisons."""

import unittest

from gj_trim_audit import compare, recommendation, review_gain, stats


def metric(value, cc=0, holes=1, joins=0):
    return {
        "iou": value,
        "soft": value,
        "iou256": value,
        "topology": {"missing_marks": 0, "opened_counters": 0, "new_counters": 0},
        "connectivity": {"joins": joins, "breaks": 0},
        "cc_diff": cc,
        "holes": holes,
        "distant": 1,
    }


class TrimComparison(unittest.TestCase):
    def test_improved_overlap_can_hide_structural_regressions(self):
        row = compare(metric(0.8, cc=-1), metric(0.9, cc=1, holes=0, joins=1), 1)
        self.assertEqual(row["worse"], "joins holes")
        self.assertEqual(row["better"], "")
        self.assertEqual(stats([row])["struct_worse"], 1)
        self.assertEqual(stats([row])["improved"], 1)

    def test_recommendation_uses_only_fit_size_and_respects_decisions(self):
        old = metric(0.8)
        new = metric(0.9)
        new["iou256"] = 0.75
        self.assertEqual(recommendation(old, new, 1, None), "propose")
        self.assertEqual(recommendation(old, new, 1, {}), "approved")
        self.assertEqual(recommendation(old, None, 1, None), "unavailable")
        self.assertEqual(recommendation(old, metric(0.95, joins=1), 1, None), "keep")

    def test_review_gain_excludes_approved_and_regressions(self):
        row = dict(approved=False, **compare(metric(0.8), metric(0.9), 1))
        self.assertTrue(review_gain(row))
        for field, value in [
            ("approved", True),
            ("delta", 0),
            ("worse", "joins"),
            ("distant_after", 2),
        ]:
            self.assertFalse(review_gain({**row, field: value}))

    def test_hold_keeps_same_weight(self):
        rows = [
            compare(metric(0.8), metric(0.9), 1),
            compare(metric(0.7), metric(0.7), 1),
        ]
        s = stats(rows)
        self.assertEqual(s["unchanged"], 1)
        self.assertAlmostEqual(s["delta"], 0.05)
        self.assertAlmostEqual(s["after"], 0.8)
