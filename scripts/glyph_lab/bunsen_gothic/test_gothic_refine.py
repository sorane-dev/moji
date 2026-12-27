"""Protect small white gaps during local outline retries."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

if __package__:
    from . import gothic_refine as refine
    from .test_gothic_contacts import strokes
    from .test_gothic_strokes import rounded
else:
    import gothic_refine as refine
    from test_gothic_contacts import strokes
    from test_gothic_strokes import rounded


class LocalRetryTests(unittest.TestCase):
    def test_detect_both_join_and_split(self):
        base = strokes()
        joined = base.copy()
        joined[100:110, 70:76] = 255
        added = refine.delta_area(base, joined)
        self.assertTrue(added[102:107, 71:75].any())
        np.testing.assert_array_equal(added, refine.delta_area(joined, base))
        self.assertFalse(refine.delta_area(base, base).any())
        self.assertTrue((joined[added] > base[added]).all())

    def letter(self):
        g = rounded()
        self.outer = g.endPtsOfContours[0] + 1
        return SimpleNamespace(
            e=SimpleNamespace(glyph=g), fixed=np.zeros(len(g.coordinates), bool)
        )

    def test_counter_near_long_edge_uses_fallback_ring(self):
        x = self.letter()
        box = np.zeros((384, 384), np.uint8)
        box[170:177, 117:124] = 255
        x.ref = SimpleNamespace(region=lambda selected: box * selected[0])
        hits = np.array([True])
        self.assertTrue(refine.freeze(x, hits, None, 0))
        self.assertFalse(x.fixed[: self.outer].any())
        self.assertEqual(x.fixed.sum(), 2)
        self.assertTrue(refine.freeze(x, hits, None, 1))
        self.assertTrue(x.fixed[self.outer :].all())
        self.assertFalse(x.fixed[: self.outer].any())
        self.assertFalse(refine.freeze(x, hits, None, 1))

    def test_contact_at_heavy_master_alone(self):
        x = self.letter()
        base = np.pad(strokes(), 64)
        x.base = {w: base for w in refine.WEIGHTS}
        trial = {w: base.copy() for w in refine.WEIGHTS}
        trial[700][140:145, 134:140] = 255
        with patch.object(refine, "distances", wraps=refine.distances) as spy:
            refine.freeze(x, None, trial, 0)
            region = spy.call_args.args[1]
        self.assertTrue(region[140:145, 134:140].any())
        self.assertEqual(region.sum(), region[140:145, 134:140].sum())

    def test_identical_has_no_protected_region(self):
        x = self.letter()
        base = np.pad(strokes(), 64)
        x.base = {w: base for w in refine.WEIGHTS}
        self.assertFalse(refine.freeze(x, None, x.base, 0))
        self.assertFalse(x.fixed.any())
