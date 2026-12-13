import unittest
from collections import Counter

import numpy as np
from align import normalize
from report import groups, paired
from score import ENGINES, iou, jis_cells, level, topology


class MilestoneTests(unittest.TestCase):
    def test_jis2004(self):
        cells = jis_cells()
        self.assertEqual(
            Counter(map(level, cells.values())),
            {0: 1183, 1: 2965, 2: 3390, 3: 1259, 4: 2436},
        )
        self.assertEqual(cells["U+4E9C"], "1-16-01")
        self.assertEqual(cells["U+304B_U+309A"], "1-04-87")
        self.assertNotIn("U+4E9C_U+E0100", cells)
        self.assertEqual(sum("_" in cp for cp in cells), 25)

    def test_only_explicit_sequences(self):
        for cp in ("U+1B001", "U+1B11E"):
            r = {
                "source": "IPA",
                "kind": "post_jmj",
                "cp": cp,
                "strokes": 2,
                "jis": None,
            }
            self.assertIn("kana", groups(r))
            r.update(cp=cp + "_U+E0102")
            self.assertNotIn("kana", groups(r))
            self.assertIn("ivs", groups(r))

    def test_paired_denominator(self):
        good = {}
        for k in (*ENGINES, "primary"):
            good[k + "_primary"] = 0.75
            good[k + "_cc"] = 1
            good[k + "_holes"] = 0
        good["standard_primary"] = 0.5
        bad = dict(good, original_primary=None)
        data = paired([good, bad], "primary")
        self.assertEqual(data["n"], 1)
        self.assertEqual(data["fitted_vs_standard"]["delta"], 0.25)
        self.assertIsNone(paired([bad], "primary"))

    def test_normalize(self):
        a = np.zeros((256, 256), dtype=np.uint8)
        a[10:42, 22:86] = 255
        b = np.zeros_like(a)
        b[112:176, 30:158] = 255
        self.assertTrue(np.array_equal(normalize(a), normalize(b)))
        self.assertEqual(normalize(a).sum(), 64 * 128)
        self.assertFalse(np.array_equal(normalize(a), normalize(a.T)))

    def test_ink(self):
        a = np.array([[[True, True], [False, False]]])
        self.assertAlmostEqual(iou(a, a.transpose(0, 2, 1))[0], 1 / 3)
        m = np.zeros((256, 256), dtype=np.uint8)
        m[10:70, 10:70] = 255
        m[20:60, 20:60] = 0
        m[90:120, 90:120] = 255
        self.assertEqual(topology(m), (2, 1))
        m[0:40, 30:50] = 0
        self.assertEqual(topology(m), (2, 0))


if __name__ == "__main__":
    unittest.main()
