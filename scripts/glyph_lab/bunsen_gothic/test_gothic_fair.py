"""Regression checks for tangent continuity along quadratic Gothic contours."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

import numpy as np
from fontTools.pens.ttGlyphPen import TTGlyphPen

if __package__:
    from . import gothic_fair as fair
    from .gothic_repair import expanded
else:
    import gothic_fair as fair
    from gothic_repair import expanded


def bent():
    pen = TTGlyphPen(None)
    pen.moveTo((160, 80))
    pen.lineTo((160, 720))
    pen.qCurveTo((360, 720), (448, 656))
    pen.qCurveTo((560, 600), (600, 400))
    pen.lineTo((600, 80))
    pen.closePath()
    g = pen.glyph()
    g.recalcBounds(None)
    return g


class CurveTests(unittest.TestCase):
    def test_small_jump_reduced_and_corners_and_coordinates_locked(self):
        g = bent()
        c = fair.Curve(g)
        shift = c.shift(fair.SPECS[1])
        self.assertIsNotNone(shift)
        self.assertGreater(np.abs(shift).max(), 0)
        self.assertLessEqual(np.linalg.norm(shift, axis=1).max(), 1.50 * 8 + 0.71)
        np.testing.assert_array_equal(shift[c.locked], 0)
        np.testing.assert_array_equal(shift[[0, 1, 6]], 0)
        before = c.xy
        after = before + shift / 8.0
        a, b, u, v = c.change(before, after)
        self.assertLess(b, a)
        self.assertLess(v, u)
        self.assertIsNone(c.change(after, before))
        np.testing.assert_equal(g.coordinates, bent().coordinates)

    def test_rotation_of_start_knot_and_explicit_line_protection(self):
        g = bent()
        c = fair.Curve(g)
        original = c.shift(fair.SPECS[1])
        i = 3
        rotated = SimpleNamespace(
            coordinates=np.roll(np.asarray(g.coordinates), -i, axis=0),
            flags=np.roll(np.asarray(g.flags), -i),
            endPtsOfContours=g.endPtsOfContours,
        )
        # The join now straddles the start of the ring.
        moved = fair.Curve(rotated).shift(fair.SPECS[1])
        np.testing.assert_array_equal(np.roll(moved, i, axis=0), original)
        rotated.flags[:] = 1
        self.assertIsNone(fair.Curve(rotated).shift(fair.SPECS[1]))

    def test_insufficient_tangents_and_step_collapse(self):
        c = fair.Curve(bent())
        points = c.xy.copy()
        points[3] = points[2]
        self.assertIsNone(c.change(c.xy, points))
        angle, size = fair.angle(points, c.prev, c.nxt)
        self.assertTrue(np.isfinite(angle).all())
        self.assertEqual(size[2], 0)
        points[:] = 0
        self.assertIsNone(
            fair.Curve(
                SimpleNamespace(coordinates=points, flags=c.on, endPtsOfContours=[6])
            ).shift(fair.SPECS[2])
        )

    def test_recompute_both_reconstructed_masters_and_reject_bad_handle(self):
        from fontTools.ttLib.tables.TupleVariation import TupleVariation

        g = bent()
        coords = np.asarray(g.coordinates)
        moves = []
        for axis in [(-1, -1, 0), (0, 1, 1)]:
            values = np.sign(coords - [385, 370]) * axis[1] * 8
            moves.append(
                TupleVariation(
                    {"wght": axis}, list(map(tuple, values.tolist())) + [(0, 0)] * 4
                )
            )
        entry = SimpleNamespace(glyph=g, moves=moves, metrics=(2048, g.xMin))
        letter = SimpleNamespace(
            e=entry,
            original=np.zeros((384, 384), np.uint8),
            shifts=np.stack([expanded(g, t) for t in moves]),
        )
        model = fair.Fair(letter)
        proposed = list(model.proposals(letter))
        self.assertTrue(proposed)
        for i, e in proposed:
            self.assertEqual(set(model.stats[i]), {"300", "400", "700"})
            for tv, motion in zip(e.moves, letter.shifts, strict=True):
                np.testing.assert_allclose(expanded(e.glyph, tv), motion, atol=0.500001)
            for a, b, u, v in model.stats[i].values():
                self.assertGreater(a, b)
                self.assertGreater(u, v)
        # Move a master back to the tangent-aligned position so reapplying
        # the regular correction would introduce a jump at that master.
        aligned = coords.copy()
        aligned[4] = [600, 600]
        aligned[3] = (aligned[2] + aligned[4]) // 2
        motion = aligned - coords
        letter.shifts[0] = motion
        moves[0].coordinates[:-4] = list(map(tuple, motion.tolist()))
        changed = fair.Fair(letter)
        self.assertFalse(list(changed.proposals(letter)))


if __name__ == "__main__":
    unittest.main()
