"""Small reproducible checks without external reference fonts."""

import unittest

import numpy as np
from check_weight_details import counters, pair_score, transitions


class ProofTest(unittest.TestCase):
    def test_align_by_pen_preserves_placement(self):
        a = np.uint8([[0, 255, 255], [0, 32, 32]])
        first = (-3, -8, a)
        self.assertEqual(pair_score(first, (-2, -8, a[:, 1:])), (0, 0.0))
        self.assertEqual(pair_score(first, (-2, -8, a)), (574, 2 / 3))
        self.assertEqual(pair_score(first, (-3, -2, a)), (1148, 1.0))

    def test_recovered_and_lost_do_not_cancel(self):
        low = {"a": (120, 0.1), "b": (222, 0.2)}
        regular = {"b": (120, 0.1), "a": (222, 0.2)}
        result = transitions([low, regular, low])["underHalfPixel"]
        self.assertEqual([r["count"] for r in result], [1, 1, 1])
        self.assertEqual(result[0]["new"], 1)
        self.assertEqual(result[0]["recovered"], 1)
        self.assertEqual(result[2]["examples"], ["a"])

    def test_counter_connectivity(self):
        stroke = np.full((9, 9), 255, np.uint8)
        stroke[2:7, 2:7] = 0
        self.assertEqual(counters(stroke)["white"], 1)
        self.assertAlmostEqual(counters(stroke)["innerInkFreeArea"], 25 / 81)
        stroke[:3, 4] = 0
        self.assertEqual(counters(stroke)["white"], 0)


if __name__ == "__main__":
    unittest.main()
