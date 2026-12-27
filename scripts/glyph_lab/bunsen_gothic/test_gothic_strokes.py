"""Exercise a variable stroke edit from its quadratic knots to its size checks."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables.TupleVariation import TupleVariation

if __package__:
    from . import gothic_crisp as crisp
    from . import gothic_strokes as strokes
    from . import gothic_style as style
    from .gothic_collection import realign
    from .gothic_geometry import Outline
    from .gothic_repair import Entry, expanded
else:
    import gothic_crisp as crisp
    import gothic_strokes as strokes
    import gothic_style as style
    from gothic_collection import realign
    from gothic_geometry import Outline
    from gothic_repair import Entry, expanded


def rounded():
    pen = TTGlyphPen(None)
    pen.moveTo((240, 352))
    pen.lineTo((240, 1408))
    pen.qCurveTo((240, 1440), (272, 1440))
    pen.lineTo((1328, 1440))
    pen.qCurveTo((1360, 1440), (1360, 1408))
    pen.lineTo((1360, 352))
    pen.qCurveTo((1360, 320), (1328, 320))
    pen.lineTo((272, 320))
    pen.qCurveTo((240, 320), (240, 352))
    pen.closePath()
    pen.moveTo((440, 560))
    pen.lineTo((1160, 560))
    pen.lineTo((1160, 1200))
    pen.lineTo((440, 1200))
    pen.closePath()
    g = pen.glyph()
    g.recalcBounds(None)
    return g


class StrokeTests(unittest.TestCase):
    def test_turn_wrapping_first_knot_keeps_exact_hole_and_iup(self):
        g = rounded()
        old = list(g.coordinates)
        n = g.endPtsOfContours[0] + 1
        moves = []
        for axis, sign in (((-1, -1, 0), -1), ((0, 1, 1), 1)):
            d = [
                (8 * sign * np.sign(x - 800), 8 * sign * np.sign(y - 880))
                for x, y in old[:n]
            ]
            d.extend([(3 * sign, 0), None, (-4 * sign, 0), None])
            moves.append(TupleVariation({"wght": axis}, d + [(0, 0)] * 4))
        e = Entry(g, moves, (2048, g.xMin))
        shifts = np.stack([expanded(g, v) for v in moves])
        plan = strokes.Plan(g, shifts)
        self.assertEqual(set(plan.changed), {0})
        self.assertEqual(plan.stats[0][1], 4)
        result = crisp.transform(e, plan, {0})
        self.assertEqual(list(g.coordinates), old)
        self.assertEqual(result.glyph.endPtsOfContours, [3, 7])
        self.assertEqual(Outline(result.glyph).hits(), 0)
        self.assertEqual(
            set(result.glyph.coordinates[:4]),
            {(240, 320), (240, 1440), (1360, 320), (1360, 1440)},
        )
        for i, move in enumerate(result.moves):
            self.assertEqual(move.coordinates[4:8], moves[i].coordinates[n : n + 4])
            np.testing.assert_array_equal(
                expanded(result.glyph, move)[4:], shifts[i, n:]
            )
            xy = (
                np.asarray(result.glyph.coordinates[:4])
                + expanded(result.glyph, move)[:4]
            )
            self.assertTrue((np.min(abs(xy - np.roll(xy, 1, 0)), axis=1) == 0).all())
        before, d = plan.assemble(set())
        np.testing.assert_array_equal(d, shifts)
        self.assertEqual(list(before.coordinates), old)
        with self.assertRaises(ValueError):
            plan.assemble({2})

    def test_protection_blocks_merges_and_slides(self):
        g = rounded()
        motion = np.zeros((2, len(g.coordinates), 2))
        plan = strokes.Plan(g, motion, fixed=np.ones(len(g.flags), bool))
        self.assertFalse(plan.changed)
        fixed = np.zeros(len(g.flags), bool)
        fixed[2] = True
        partial = strokes.Plan(g, motion, fixed=fixed)
        part = partial.changed[0]
        self.assertIn(tuple(g.coordinates[2]), list(map(tuple, part.points * 8)))
        with self.assertRaises(ValueError):
            strokes.Plan(g, motion[:, :-2])
        with self.assertRaises(ValueError):
            strokes.Plan(g, motion, fixed=fixed[:-1])

    def test_isolated_stroke_rejects_holes_and_nonstrokes(self):
        p = np.array(
            [
                [20.0, 46],
                [20, 56],
                [28, 59],
                [84, 60],
                [90, 56],
                [90, 45],
                [83, 42],
                [30, 42],
            ]
        )
        shift = np.zeros((2, len(p), 2))
        points, flags, d = strokes.narrow(p, shift, 0.78)
        self.assertIn(len(points), (4, 6))
        self.assertEqual(len(points), len(flags))
        self.assertEqual(d.shape, (2, len(points), 2))
        self.assertIsNone(strokes.narrow(p[::-1], shift, 0.78))
        self.assertIsNone(strokes.narrow(p / 10, shift, 0.78))

    def test_changed_bounds_keep_vertical_origin_and_advances(self):
        name = "mj000100"
        a = rounded()
        b = rounded()
        b.yMax += 19
        b.xMin -= 11
        values = {
            "hmtx": {name: (2048, a.xMin)},
            "vmtx": {name: (2048, 362)},
            "head": SimpleNamespace(unitsPerEm=2048),
        }
        realign(values, 0, name, a, b, (2048, b.xMin))
        self.assertEqual(values["hmtx"][name], (2048, b.xMin))
        self.assertEqual(values["vmtx"][name], (2048, 343))
        self.assertEqual(343 + b.yMax, 362 + a.yMax)
        for index, width, left in [
            (1, 2048, b.xMin),
            (0, 1000, b.xMin),
            (0, 2048, a.xMin),
        ]:
            values["hmtx"][name] = (2048, a.xMin)
            with self.assertRaises(ValueError):
                realign(values, index, name, a, b, (width, left))

    def test_no_credit_for_swapping_two_counters_or_pairs(self):
        a = np.array([1, 2, 0])
        b = np.array([1, 0, 2])
        delta, affected, blocked, worse = crisp.issues(a, b, True)
        np.testing.assert_array_equal(delta, [0, 0])
        self.assertTrue(blocked)
        self.assertFalse(worse)
        self.assertTrue(affected[1])
        a = np.array([1, 1, 2])
        b = np.array([3, 4, 4])
        self.assertTrue(crisp.issues(a, b, False)[2])

    def test_every_primary_setting_is_checked_against_the_same_font(self):
        ref = SimpleNamespace(count=2)
        old = {w: "old" for w in crisp.WEIGHTS}
        new = {w: "new" for w in crisp.WEIGHTS}

        def observe(ref, face, gid, size, dx, dy):
            if face == "new" and size == 16:
                return np.array([0, 1])
            return np.array([1, 2])

        cache = {}
        with patch.object(crisp, "observed", side_effect=observe):
            delta, bad = crisp.screen(ref, old, 1, new, 5, cache)
            np.testing.assert_array_equal(bad, [True, False])
            self.assertEqual(delta[0, :, 0].sum(), 3)
            _, bad = crisp.screen(ref, old, 1, old, 5, cache)
            self.assertFalse(bad.any())
            self.assertEqual(len(cache), 3 * 61)


class StyleTests(unittest.TestCase):
    def test_square_and_narrow_white_gaps(self):
        a = np.zeros((256, 256), np.uint8)
        a[28:190, 45:61] = 255
        values = style.measure(a)
        self.assertAlmostEqual(values[0], 1.0)
        self.assertAlmostEqual(values[1], values[2])
        self.assertEqual(values[3], 0)
        self.assertEqual(values[4], 16)
        self.assertEqual(values[5], 0)
        a[28:190, 63:79] = 255
        self.assertEqual(style.measure(a)[5], 1)
        with self.assertRaises(ValueError):
            style.measure(a * 0)
        with self.assertRaises(ValueError):
            style.measure(a[:200])

    def test_error_penalizes_excess_corners_and_clusters_by_radical(self):
        x = np.ones((4, 3, len(style.FEATURES)))
        x[:, 0, 0] = 4
        x[:, 1, 0] = 2
        x[:, 1, 1] = 4
        s = style.summarize(x, np.array([12, 13, 14, 13]))
        self.assertEqual(s["radicals"], 3)
        self.assertEqual(s["metrics"]["straight"]["gain95"], [2.0, 2.0])
        self.assertEqual(s["metrics"]["axis_corners"]["gain95"], [-3.0, -3.0])
        with self.assertRaises(ValueError):
            style.summarize(x, np.array([1, 2]))


if __name__ == "__main__":
    unittest.main()
