"""Regression tests for multi-font selection."""

import unittest

import numpy as np
from fit_shared import choose, counts, pattern


def candidate(weight, ipa, noto, raw=0.85, **kwargs):
    return {
        "weight": weight,
        "ipa": {"score": ipa, "raw": raw},
        "noto": {"score": noto},
        "score": (ipa + noto) / 2,
        "flags": [],
        "gap": [0, 0, 0, 0],
        **kwargs,
    }


class SharedFit(unittest.TestCase):
    def test_separate_control_and_selection(self):
        seed = candidate(None, 0.80, 0.30)
        control = candidate(0, 0.85, 0.28)
        shared = candidate(0.55, 0.79, 0.35)
        self.assertEqual(choose([seed, control, shared]), (seed, control, shared))
        self.assertEqual(choose([seed]), (seed, seed, seed))

    def test_guards(self):
        seed = candidate(None, 0.80, 0.30)
        rejected = [
            candidate(0.75, 0.74, 0.55),
            candidate(0.55, 0.81, 0.55, raw=0.80),
            candidate(0.55, 0.81, 0.55, gap=[0, 1, 0, 0]),
            candidate(0.55, 0.81, 0.55, flags=["描画枠に接触"]),
            candidate(0.55, 0.87, 0.29),
            candidate(0.55, 0.78, 0.31),
        ]
        self.assertEqual(choose([seed, *rejected]), (seed, seed, seed))

    def test_topology_and_stroke_headers(self):
        mask = np.zeros((256, 256), np.uint8)
        mask[30:150, 30:150] = 255
        mask[40:140, 40:140] = 0
        mask[170:190, 30:60] = 255
        self.assertEqual(counts(mask), (1, 2, 1, 2))
        self.assertEqual(
            pattern("1:7:8:0:0:1:1$2:32:7:0:0:1:1:2:2"), [["1", "7", "8"], ["2", "32", "7"]]
        )


if __name__ == "__main__":
    unittest.main()
