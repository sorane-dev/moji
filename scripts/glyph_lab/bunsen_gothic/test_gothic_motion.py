"""Exercise motion direction, new contact repair, checked IUP and paired decisions."""

import copy
import unittest

import numpy as np
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.varLib import iup

if __package__:
    from . import gothic_bench as bench
    from . import gothic_motion as motion
    from .build_vf_gothic import contour_features_oncurve
    from .gothic_geometry import Outline
    from .optimize_vf import iup_worker
else:
    import gothic_bench as bench
    import gothic_motion as motion
    from build_vf_gothic import contour_features_oncurve
    from gothic_geometry import Outline
    from optimize_vf import iup_worker


def bars():
    pen = TTGlyphPen(None)
    for x in (100, 225):
        pen.moveTo((x, 100))
        pen.lineTo((x, 800))
        pen.lineTo((x + 100, 800))
        pen.lineTo((x + 100, 100))
        pen.closePath()
    g = pen.glyph()
    g.recalcBounds(None)
    return g


class MotionTests(unittest.TestCase):
    def test_largest_ring_sets_direction_for_all_controls(self):
        # A small inner ring comes first. The outer has an off-curve control.
        pts = np.array(
            [
                (120, 155),
                (140, 155),
                (140, 170),
                (120, 170),
                (20, 90),
                (20, 230),
                (130, 250),
                (250, 230),
                (255, 88),
            ]
        )
        flags = np.array([1, 1, 1, 1, 1, 1, 0, 1, 1])
        reverse = np.array([0, 3, 2, 1, 4, 8, 7, 6, 5])
        image = np.zeros((400, 400), np.uint8)
        a, i = contour_features_oncurve(image, pts, flags, [3, 8])
        b, j = contour_features_oncurve(image, pts[reverse], flags[reverse], [3, 8])
        self.assertEqual(a.shape, (8, 784))
        self.assertEqual(list(i), [0, 1, 2, 3, 4, 5, 7, 8])
        np.testing.assert_array_equal(a, b[np.argsort(reverse[j])])

    def test_touching_bars_move_together_instead_of_crossing(self):
        outline = Outline(bars())
        d = np.array([(-20, -10), (-20, 10), (20, 10), (20, -10)] * 2, dtype=np.float64)
        self.assertEqual(outline.hits(), 0)
        self.assertLess(outline.protect(d, 1, 32), 0)
        self.assertGreater(outline.protect(d, 1, 32, edit=True), 0)
        self.assertEqual(outline.protect(d, 1, 100), 0)
        self.assertTrue(np.any(d))
        with self.assertRaises(ValueError):
            outline.protect(d[:3], 1, 32)

    def test_expanded_iup_preserves_phantom_points_and_geometry(self):
        g = bars()
        shifts = np.array(
            [(-20, 20), (-20, -20), (20, -20), (20, 20)] * 2, dtype=np.float32
        )
        d = np.stack([-shifts, shifts * 0.4, shifts], axis=1)
        result, stats = motion.variations(g, d)
        self.assertEqual(len(result), 2)
        for side, tv in enumerate(result):
            vals = iup.iup_delta(
                tv.coordinates, list(g.coordinates) + [(0, 0)] * 4, g.endPtsOfContours
            )
            np.testing.assert_array_equal(np.array(vals[-4:]), np.zeros((4, 2)))
            self.assertGreater(stats[side]["scale"], 0)
            self.assertEqual(
                Outline(g).protect(np.array(vals[:-4], dtype=np.float64), side, 32), 0
            )
        with self.assertRaises(ValueError):
            motion.variations(g, d[:-1])

    def test_second_compaction_never_changes_the_expanded_deltas(self):
        g = bars()
        coords = list(g.coordinates) + [(0, 0)] * 4
        ends = g.endPtsOfContours
        sparse = [(1, 2), None, None, None] * 2 + [None] * 4
        original = [(3, 4), (3, 4), (6, 5), (3, 4)] * 2 + [(0, 0)] * 4
        packed, total, _ = iup_worker([("bars", coords, ends, [sparse, original])])
        self.assertEqual(total, len(original))
        a, b = packed[0][1]
        self.assertEqual(a, sparse)
        self.assertEqual(list(iup.iup_delta(b, coords, ends)), original)

    def test_local_decay_only_changes_nearby_points(self):
        g = bars()
        d = np.full((8, 2), 10.0)
        region = np.zeros((256, 256), np.uint8)
        region[160:172, 10:16] = 255
        both = motion.damp_near(g, d, region, 7)
        self.assertTrue((both[:2] == 0).all())
        np.testing.assert_array_equal(both[4:], d[4:])


class BenchmarkTests(unittest.TestCase):
    def test_rejections_and_mismatched_samples(self):
        row = {
            "cp": 5,
            "group": 1,
            "status": "standard",
            "stroke": 0,
            "counter": 0,
            "lost": False,
            "merged": 0,
            "far": 0,
            "mass": 1.0,
            "raw": 0.6,
            **{f"iou{s}": 0.6 for s in bench.SIZES},
        }
        base = {"sample": {"input": "abc"}, "rows": [row]}
        test = copy.deepcopy(base)
        for s in bench.SIZES:
            test["rows"][0][f"iou{s}"] = 0.7
        self.assertEqual(bench.compare(base, test)["review"], [])
        test["rows"][0].update(status="rejected", lost=True, merged=2, far=132)
        self.assertEqual(
            set(bench.compare(base, test)["review"]),
            {"rejected_fit", "lost", "merged", "distant"},
        )
        test["rows"][0]["cp"] = 6
        with self.assertRaises(ValueError):
            bench.compare(base, test)
        test["sample"]["input"] = "different"
        with self.assertRaises(ValueError):
            bench.compare(base, test)


if __name__ == "__main__":
    unittest.main()
