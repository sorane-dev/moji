"""Check opposing-edge fitting, incl. repeated points at variable masters."""

from __future__ import annotations

import unittest

import numpy as np

if __package__:
    from . import gothic_rails as rails
    from .gothic_repair import expanded
    from .test_gothic_parts import variable
    from .test_gothic_strokes import rounded
else:
    import gothic_rails as rails
    from gothic_repair import expanded
    from test_gothic_parts import variable
    from test_gothic_strokes import rounded


class RailTests(unittest.TestCase):
    def test_direction_and_fractional_runs_do_not_cross_voids(self):
        a = np.zeros((256, 256), np.uint8)
        a[:25, 42:54] = 255
        a[:25, 41] = 51
        a[:25, 54] = np.arange(25) * 10
        a[13] = 0
        a[40:54, :15] = 255
        a[50:62, 208:] = 255
        a[60:76, 71:75] = 255
        a[70:90, 80:107] = 255
        runs = rails.scan(a)
        self.assertEqual(len(runs[0]), 24)
        np.testing.assert_allclose(runs[3], 41.8)
        np.testing.assert_allclose(runs[4], 54 + runs[0] * 10 / 255.0)
        s = rails.lines(runs, rails.PROFILES[0])
        np.testing.assert_allclose(s[:, :2], [[0, 13], [14, 25]])
        np.testing.assert_allclose(s[:, 2], 54 + np.array([6, 19]) * 10 / 255.0)
        np.testing.assert_array_equal(s[:, 3], 1)
        flipped = rails.lines(rails.scan(a[:, ::-1]), rails.PROFILES[0])
        np.testing.assert_allclose(flipped[:, 2], 256 - s[:, 2])
        np.testing.assert_array_equal(flipped[:, 3], -1)
        for profile in rails.PROFILES:
            self.assertEqual(rails.lines(rails.scan(a * 0), profile).shape, (0, 5))
        with self.assertRaisesRegex(ValueError, "grayscale"):
            rails.scan(a[1:])

    def test_tolerant_tracking_does_not_wrap_at_the_em_boundary(self):
        y = np.arange(256)
        at = 50 + (y % 2)
        np.testing.assert_array_equal(rails.clusters(y, at, True), 0)
        y[127:] += 1
        y[-1] = 255
        roots = rails.clusters(y[:-1], at[:-1], True)
        np.testing.assert_array_equal(roots[:127], 0)
        np.testing.assert_array_equal(roots[127:], 127)
        np.testing.assert_array_equal(rails.clusters(y, at, False), at)

    def test_clockwise_edges_transpose_and_collinear_knots_vote_together(self):
        p = np.array([[40, 10], [53, 10], [53, 25], [53, 40], [40, 40]], float)
        nxt = rails.projection.links([4])
        prev = nxt.argsort()
        group = rails.projection.groups(nxt, p[:, 0] == p[nxt, 0])
        spans = np.array([[10, 40, 52.25, 1, 0.5]])

        def fit(points, axis, runs):
            return rails.align(points, prev, nxt, axis, group, runs, rails.PROFILES[0])

        d = fit(p, 0, spans)
        np.testing.assert_allclose(d, [0, -0.75, -0.75, -0.75, 0])
        spans[0, 3] = -1
        np.testing.assert_array_equal(fit(p, 0, spans), 0)
        np.testing.assert_allclose(fit(p[:, ::-1], 1, spans), d)
        spans[0, 1] = 26
        np.testing.assert_array_equal(fit(p[:, ::-1], 1, spans), 0)

    def test_compact_reuses_anchor_at_seam_and_preserves_iup(self):
        e = variable(rounded())
        self.assertIs(rails.compact(e), e)
        g = e.glyph
        g.coordinates[11] = g.coordinates[0]
        g.coordinates[2] = g.coordinates[3]
        shifts = [expanded(g, tv) for tv in e.moves]
        h = rails.compact(e)
        self.assertEqual(h.glyph.endPtsOfContours, [9, 13])
        self.assertEqual(sum(h.glyph.flags), sum(g.flags))
        np.testing.assert_array_equal(
            h.glyph.coordinates, np.delete(g.coordinates, [2, 11], axis=0)
        )
        for j, tv in enumerate(h.moves):
            np.testing.assert_allclose(
                expanded(h.glyph, tv),
                np.delete(shifts[j], [2, 11], axis=0),
                atol=0.500001,
            )
            self.assertEqual(tv.coordinates[-8:], e.moves[j].coordinates[-8:])
        g.flags[3] = 0
        self.assertIsNone(rails.compact(e))
        for j in range(12):
            g.coordinates[j] = g.coordinates[0]
        self.assertIsNone(rails.compact(e))

    def test_motion_must_follow_axis_and_ranking_protects_stem_width(self):
        e = variable(rounded())
        for tv in e.moves:
            offsets = (
                np.sign(np.asarray(e.glyph.coordinates) - [800, 880])
                * tv.axes["wght"][1]
                * 8
            ).astype(int)
            offsets[12:] *= -1
            tv.coordinates[:-4] = list(map(tuple, offsets.tolist()))
        self.assertTrue(rails.stable(e))
        e.moves[0].coordinates = e.moves[1].coordinates
        self.assertFalse(rails.stable(e))
        start = np.array([0.60, 6.0, 8.0, 0.32, 14.0, 0.012, 0.23])
        goal = np.array([0.63, 7.0, 9.0, 0.24, 14.0, 0.012, 0.23])
        trial = goal.copy()
        self.assertGreater(rails.rank(start, trial, goal), 0.0)
        trial[3] = 0.319
        self.assertIsNone(rails.rank(start, trial, goal))
        trial[3] = 0.24
        trial[0] = 0.68
        self.assertIsNone(rails.rank(start, trial, goal))


if __name__ == "__main__":
    unittest.main()
