"""No fonts or dump required for these stroke-report regression checks."""

import unittest
from unittest.mock import patch

import numpy as np
from crown_strokes import combined, second_inputs, stable, summary


def quality(joins):
    return {
        "connectivity": {"joins": joins, "breaks": 0},
        "topology": {"missing_marks": 0},
    }


def draft(name, joins):
    return {
        "id": name,
        "group": "grass",
        "cp": "U+4E00",
        "target": "音",
        "choices": [{"char": "音", "score": 0.9}],
        "deps": {"example": "data"},
        "fit": {
            "quality": quality(joins),
            "stroke": 3,
            "image": "first",
            "kage": "local",
            "reference": "ref",
        },
        "holds": ["connectivity"] if joins else [],
    }


class StrokeReportTest(unittest.TestCase):
    def test_second_pass(self):
        old = draft("A", 2)
        old["fit"]["image"] = "old"
        first = [draft("A", 1), draft("B", 0)]
        pairs = list(
            second_inputs([old, draft("B", 1)], [{"id": "A"}, {"id": "B"}], first)
        )
        self.assertEqual(len(pairs), 1)
        row, job = pairs[0]
        self.assertEqual(
            (row["first_image"], job["locked"], job["kage"]), ("old", 3, "local")
        )
        second = draft("A", 0)
        second["fit"].update(before=quality(1), stroke=5)
        second["choices"][0]["char"] = "取"
        total = combined(first, [second])
        self.assertEqual(
            (total["improved"], total["resolved"], total["kept"]), (2, 2, 2)
        )
        self.assertEqual(total["known_kept_bases"], 1)
        self.assertEqual(total["wrong_known"], ["A"])
        second["fit"]["stroke"] = 3
        with self.assertRaises(ValueError):
            combined(first, [second])

    def test_source_and_cumulative_crossing_drift(self):
        row = draft("A", 1)
        test = {
            "id": "A",
            "before": quality(1),
            "original": "first",
            "reference": "ref",
            "fit": {"image": "second"},
        }
        counts = {"ref": 0.0, "old": 0.0, "first": 0.04, "second": 0.08}
        with patch(
            "crown_strokes.ink_crossings", side_effect=lambda s: np.array([counts[s]])
        ):
            self.assertTrue(stable(row, test))
            row["first_image"] = "old"
            self.assertFalse(stable(row, test))
            self.assertEqual(test["status"], "crossings")
            test["reference"] = "changed"
            with self.assertRaises(ValueError):
                stable(row, test)

    def test_no_gj_ground_truth(self):
        m = {
            "group": "gj",
            "status": "improved",
            "contacts": 1,
            "tried": 2,
            "hold": "",
            "hit": None,
            "clean": True,
            "joins": 1,
            "after_joins": 0,
            "source": "inside",
            "mode": "shift",
            "iou": 0.65,
            "after_iou": 0.66,
            "before256": 0.63,
            "after256": 0.64,
        }
        self.assertIsNone(summary([m])["gj"]["wrong_kept"])
        self.assertEqual(summary([m])["all"]["known_kept"], 0)


if __name__ == "__main__":
    unittest.main()
