"""Local measurements use the same evaluation raster and window for both versions."""

import unittest

import numpy as np
from gj_terminal_report import endpoint_errors


class Endpoints(unittest.TestCase):
    def test_a_global_gain_can_hide_damage_at_a_terminal(self):
        ref = np.ones((256, 256), dtype=bool)
        before, after = ref.copy(), ref.copy()
        before[100:102, 100] = False
        after[0, 1] = False
        windows = [{"x": 0, "y": 0}, {"x": 78, "y": 78}]
        endpoint_errors(
            windows,
            {"ref": ref, "before": before, "after": after},
            {"before": 1 - 2 / ref.size, "after": 1 - 1 / ref.size},
        )
        self.assertEqual([(c["before"], c["after"]) for c in windows], [(0, 1), (2, 0)])

    def test_reject_stale_preview(self):
        ref = np.ones((256, 256), dtype=bool)
        with self.assertRaisesRegex(ValueError, "image and IoU disagree"):
            endpoint_errors(
                [], {"ref": ref, "before": ref}, {"id": "GJ", "before": 0.7}
            )
