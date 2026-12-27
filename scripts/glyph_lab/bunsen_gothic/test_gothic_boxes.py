"""Reference-bounded opening of rectangular white counters in variable outlines."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

import numpy as np
from fontTools.pens.ttGlyphPen import TTGlyphPen

if __package__:
    from . import gothic_boxes as boxes
    from .gothic_repair import expanded
    from .gothic_screen import Enclosures
    from .test_gothic_parts import variable
    from .test_gothic_strokes import rounded
else:
    import gothic_boxes as boxes
    from gothic_repair import expanded
    from gothic_screen import Enclosures
    from test_gothic_parts import variable
    from test_gothic_strokes import rounded


def reference():
    a = np.zeros((256, 256), np.uint8)
    a[46:186, 30:170] = 255
    a[76:156, 55:145] = 0
    return Enclosures(np.pad(a, 64), 290)


class BoxTests(unittest.TestCase):
    def test_source_direction_and_depth_limits(self):
        bounds = boxes.bounds(reference())
        np.testing.assert_array_equal(bounds, [[[55, 70], [145, 150]]])
        corners = bounds[0][boxes.CORNERS, np.arange(2)]
        self.assertEqual(boxes.match(corners, bounds), 0)
        self.assertIsNone(boxes.match(corners, bounds * 2))
        self.assertIsNone(boxes.match(corners[::-1], bounds))
        self.assertIsNone(boxes.match(corners + [20, 30], bounds))
        self.assertIsNone(boxes.match(corners[:3], bounds))
        self.assertIsNone(boxes.match(np.insert(corners, 1, [64, 108], axis=0), bounds))
        self.assertIsNone(boxes.match(corners * [1, 0.05], bounds))

    def test_compact_cell_preserves_area_and_needs_an_unambiguous_source(self):
        p = np.array([[22, 32], [30, 24], [38, 32], [30, 40]], float)
        ref = np.array([[22, 24], [38, 40]])
        self.assertIsNone(boxes.match(p, [ref]))
        self.assertEqual(boxes.compact_match(p, [ref]), 0)
        for invalid in [p[::-1], p + 6, p[:3], np.insert(p, 1, [30, 32], axis=0)]:
            self.assertIsNone(boxes.compact_match(invalid, [ref]))
        self.assertIsNone(boxes.compact_match(p, [ref, ref]))
        self.assertIsNone(boxes.compact_match(4 * p, [4 * ref]))
        a, b = boxes.compact_box(p, ref)
        self.assertAlmostEqual(np.prod(b - a), 128)
        np.testing.assert_array_equal(a + b, ref.sum(0))

    def test_failed_cell_only_is_restored_with_its_master_deltas(self):
        pen = TTGlyphPen(None)
        for path in (
            [(26, 30), (26, 96), (106, 96), (106, 30)],
            [(40, 60), (51, 49), (62, 60), (51, 71)],
            [(71, 60), (82, 49), (93, 60), (82, 71)],
        ):
            pen.moveTo(tuple(8 * t for t in path[0]))
            for xy in path[1:]:
                pen.lineTo(tuple(8 * t for t in xy))
            pen.closePath()
        g = pen.glyph()
        g.recalcBounds(None)
        e = variable(g)
        for v in e.moves:
            d = np.asarray(g.coordinates)
            centre = np.repeat([[66, 63], [51, 60], [82, 60]], 4, axis=0)
            shift = np.sign(d - 8 * centre) * 8 * v.axes["wght"][1]
            shift[4:] *= -1
            v.coordinates[:-4] = list(map(tuple, shift.tolist()))
        a = np.zeros((256, 256), np.uint8)
        a[226 - 96 : 226 - 30, 26:106] = 255
        a[226 - 71 : 226 - 49, 40:62] = 0
        a[226 - 71 : 226 - 49, 71:93] = 0
        ref = Enclosures(np.pad(a, 64), 290)
        letter = SimpleNamespace(
            e=e, ref=ref, shifts=np.stack([expanded(g, v) for v in e.moves])
        )
        plan = boxes.Boxes(letter)
        profile, first = next(plan.proposals(letter))
        self.assertNotEqual(first.glyph.coordinates[4:8], g.coordinates[4:8])
        self.assertIsNone(plan.retry(letter, profile, np.array([False, False])))
        self.assertIsNone(plan.retry(letter, profile, np.array([True, True])))
        k, second = plan.retry(letter, profile, np.array([True, False]))
        self.assertEqual(second.glyph.coordinates[:8], g.coordinates[:8])
        self.assertEqual(second.glyph.coordinates[8:], first.glyph.coordinates[8:])
        for old, new in zip(e.moves, second.moves, strict=True):
            self.assertEqual(old.coordinates[:8], new.coordinates[:8])
        self.assertIsNone(plan.retry(letter, k, np.array([False, True])))

    def test_improvement_requires_better_fill_without_master_regression(self):
        # The true square has fewer detected angles after simplification.
        square = np.zeros((256, 256), np.uint8)
        square[58:148, 70:160] = 255
        square[80:126, 92:138] = 0
        diamond = square.copy()
        y, x = np.indices(diamond.shape)
        region = (y >= 80) & (y < 126) & (x >= 92) & (x < 138)
        diamond[region & (abs(y - 103) + abs(x - 115) > 23)] = 255
        a, b = np.pad(diamond, 64), np.pad(square, 64)
        plan = boxes.Boxes.__new__(boxes.Boxes)
        plan.masks = None
        before = np.array([0.60, 6.0, 9.0, 0.32, 14.0, 0.012, 0.23])
        after = np.array([0.61, 6.0, 8.0, 0.29, 14.0, 0.012, 0.225])
        letter = SimpleNamespace(
            original=b,
            base=dict.fromkeys([300, 400, 700], a),
            before=before,
            expected=after,
        )
        self.assertGreater(plan.rank(letter, after, b), 0)
        self.assertIsNone(plan.rank(letter, after, a))
        self.assertTrue(plan.retained(letter, {300: b, 700: b}))
        closed = b.copy()
        closed[64 + 80 : 64 + 126, 64 + 92 : 64 + 138] = 255
        self.assertFalse(plan.retained(letter, {300: b, 700: closed}))
        self.assertIsNone(plan.rank(letter, after, closed))
        good = dict.fromkeys([300, 400, 700], b)
        self.assertTrue(boxes.preserved(plan.masks, letter.base, good))
        self.assertTrue(boxes.preserved([], good, letter.base))
        for w in good:
            self.assertFalse(boxes.preserved(plan.masks, good, {**good, w: a}))
            self.assertFalse(boxes.preserved(plan.masks, good, {**good, w: closed}))
        letter.base[400] = b
        self.assertIsNone(plan.rank(letter, after, a))

    def test_only_corresponding_nearby_walls_move_together(self):
        refs = {
            0: np.array([[20, 30], [44, 50]]),
            1: np.array([[20, 59], [43, 78]]),
            2: np.array([[20, 90], [82, 124]]),
        }
        estimates = {
            0: np.array([[19.0, 32.0], [40.0, 49.0]]),
            1: np.array([[17.0, 61.0], [43.0, 77.0]]),
            2: np.array([[17.0, 88.0], [78.0, 120.0]]),
        }
        ab = boxes.aligned(0, estimates, refs)
        np.testing.assert_array_equal(ab, [[18, 32], [40, 49]])
        np.testing.assert_array_equal(estimates[0], [[19, 32], [40, 49]])

    def test_outer_points_and_master_motion_untouched(self):
        g = rounded()
        e = variable(g)
        for tv in e.moves:
            d = (
                np.sign(np.asarray(g.coordinates) - [800, 880])
                * tv.axes["wght"][1]
                * 16
            )
            d[12:] *= -1
            tv.coordinates[:-4] = list(map(tuple, d.tolist()))
        x = SimpleNamespace(
            e=e, ref=reference(), shifts=np.stack([expanded(g, tv) for tv in e.moves])
        )
        self.assertFalse(list(boxes.Boxes(x).proposals(x)))
        g.coordinates[13] = (1144, 568)
        trial = list(boxes.Boxes(x).proposals(x))
        self.assertTrue(trial)
        for _, y in trial:
            self.assertEqual(y.glyph.coordinates[:12], g.coordinates[:12])
            for tv, other in zip(e.moves, y.moves, strict=True):
                self.assertEqual(tv.coordinates[:12], other.coordinates[:12])
                master = (
                    np.asarray(y.glyph.coordinates)[12:] + expanded(y.glyph, other)[12:]
                )
                np.testing.assert_array_equal(
                    np.diff(master, axis=0, append=master[:1]).prod(1), 0
                )
        self.assertEqual(g.coordinates[13], (1144, 568))


if __name__ == "__main__":
    unittest.main()
