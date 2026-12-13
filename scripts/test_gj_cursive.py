"""Verify that a brush cannot silently migrate to a different KAGE definition."""

import unittest

from gj_cursive import package


class GjTest(unittest.TestCase):
    def setUp(self):
        self.row = {
            "kage": "jgj-000541",
            "group": "recorded",
            "original": "jgj-000541",
            "mk": "4",
            "cp": "U+10021C",
            "gid": "542",
            "raw": "99:0:0:0:0:200:200:k",
            "deps": {"k": "old"},
        }
        source = {
            "iou": 0.95,
            "iou256": 0.94,
            "cc_diff": 0,
            "holes": 0,
            "connectivity": {},
            "topology": {},
        }
        self.result = {
            "id": self.row["kage"],
            "gid": 542,
            "cp": self.row["cp"],
            "standard": {"raw": self.row["raw"], "deps": {"k": "old"}},
            "metrics": {"source": source, "fill": {**source, "iou": 0.97, "iou256": 0.93}},
            "selection": {"mode": "source", "structure_errors": 0},
            "holes": 0,
            "fill_brush": {"version": 1, "paths": [{}]},
        }

    def test_standard_and_changed_part(self):
        data, _ = package(self.row, self.result)
        self.assertNotIn("brush", data)
        self.row["deps"]["k"] = "changed"
        with self.assertRaises(ValueError):
            package(self.row, self.result)

    def test_validation_warns_without_reselecting(self):
        self.result["selection"]["mode"] = "fill"
        data, metrics = package(self.row, self.result)
        self.assertEqual(metrics["mode"], "fill")
        self.assertEqual(data["flags"], ["256px低下"])
        self.assertEqual(data["brush"], self.result["fill_brush"])
        self.assertEqual(data["standard"], self.result["standard"])
