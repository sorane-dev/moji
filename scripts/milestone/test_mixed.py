import unittest

import numpy as np
from corpus import route
from mixed import CHOICES, candidates
from snapshot import METRICS, pack_metrics
from variants import overlap


class MixedTests(unittest.TestCase):
    def test_tiny_loss_survives_display_rounding(self):
        row = dict.fromkeys(METRICS, "")
        row.update(standard_noto="0.63901676", selected_noto="0.63901607")
        scores = dict(zip(METRICS, pack_metrics(row)))
        self.assertLess(scores["selected_noto"], scores["standard_noto"])
        self.assertIsNone(scores["selected_ipa"])

    def test_route(self):
        row = {"source": "IPA", "active": "True", "level": "", "cp": "U+4E00_U+E0101"}
        self.assertEqual(route(row), "ivs")
        row.update(cp="U+1B001")
        self.assertEqual(route(row), "kana")
        row.update(cp="U+0395")
        self.assertEqual(route(row), "layout")
        row.update(source="GJ", ref="gj000541")
        self.assertEqual(route(row), "recorded")
        row.update(ref="gj000693")
        self.assertEqual(route(row), "visual")
        row.update(ref="gj005326")
        self.assertEqual(route(row), "gj")
        row.update(active="False")
        self.assertEqual(route(row), "blank")

    def test_signed_difference(self):
        base = np.asarray([[0, 1], [1, 0], [0, 1], [0, 0]], bool)
        variant = np.asarray([[1, 0], [0, 1], [1, 0], [0, 0]], bool)
        data = overlap(base, variant)
        self.assertEqual(data["standard_signed"], 0)
        self.assertEqual(data["brush_signed"], 1)
        self.assertEqual(data["selected_diff"], 0)

    def test_human_decision_bound_to_its_glyph(self):
        ref = np.zeros((2, 256, 256), np.uint8)
        ref[:, 12:20, 55:68] = 255
        data = {"ipa": ref, "standard": ref}
        data.update({k: np.roll(ref, 5, axis=1) for k in CHOICES})
        rows = candidates(
            data, [{"route": "visual", "approved": a} for a in (True, False)]
        )
        self.assertEqual([r["method"] for r in rows], ["approved", "standard"])
        np.testing.assert_array_equal(data["selected"][0], data["control"][0])
        np.testing.assert_array_equal(data["selected"][1], ref[1])
