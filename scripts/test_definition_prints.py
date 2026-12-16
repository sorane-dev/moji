"""Spatial checks for the optional independent FreeType pass."""

import unittest

import numpy as np

from check_definition_prints import EXTRA, GRIDS, bridge, changed, evidence, locate


class BridgeTests(unittest.TestCase):
    def test_reference_must_also_join_across_the_corridor(self):
        for side, phase in GRIDS + EXTRA:
            with self.subTest(side=side, phase=phase):
                scale = side / 200
                a = round(scale * 100 + phase - 0.5)
                b = round(scale * 108 + phase - 0.5)
                full = np.zeros((side, side), np.uint8)
                full[a - 2 : a + 3, a - 40 : b + 40] = 255
                gap = full.copy()
                mid = (a + b) // 2
                gap[:, mid] = 0
                gap[a, mid] = 65
                for source, target, p in [
                    (full, gap, {"start": [100, 100], "end": [108, 100]}),
                    (full.T, gap.T, {"start": [100, 100], "end": [100, 108]}),
                    (full, gap, {"start": [108, 100], "end": [100, 100]}),
                ]:
                    self.assertTrue(all(bridge(source, p, phase)))
                    self.assertFalse(any(bridge(target, p, phase)))
                    self.assertEqual(
                        evidence(source, target, source, p, phase), (True, False)
                    )
                    self.assertEqual(
                        evidence(source, source, target, p, phase), (False, True)
                    )
                    self.assertEqual(
                        evidence(target, target, source, p, phase), (False, False)
                    )

    def test_cached_ground_preserves_region_coordinates(self):
        ground = np.zeros((256, 256), np.uint8)
        ground[20:208, 20:208] = 255
        hole = ground.copy()
        hole[44:188, 44:188] = 0
        cache = {}
        before = locate(ground, ground, cache)
        after = locate(ground, hole, cache)
        self.assertEqual(after, locate(ground, hole, {}))
        self.assertEqual(after[0]["rect"], [44, 44, 188, 188])
        self.assertTrue(changed(before, after)[0])
        self.assertEqual(changed(after, before), (False, after))


if __name__ == "__main__":
    unittest.main()
