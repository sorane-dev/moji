"""Normal displacement is optional and must respect vector and font invariants."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

if __package__:
    from . import gothic_projection as projection
    from . import gothic_refine as refine
    from .gothic_repair import expanded
    from .test_gothic_parts import variable
    from .test_gothic_strokes import rounded
else:
    import gothic_projection as projection
    import gothic_refine as refine
    from gothic_repair import expanded
    from test_gothic_parts import variable
    from test_gothic_strokes import rounded


class ProjectionTests(unittest.TestCase):
    def test_normal_shift_and_baseline(self):
        a = np.zeros((256, 256), np.uint8)
        a[32:160, 50:90] = 255
        b = np.zeros_like(a)
        b[30:160, 50:92] = 255
        p = np.array([[[90, 126], [70, 194], [50, 126], [70, 66]]])
        out = projection.sample(projection.correction(a, b), p)
        np.testing.assert_allclose(out, [[[2, 0], [0, 2], [0, 0], [0, 0]]], atol=0.1)
        self.assertFalse(projection.correction(a, a).any())
        with self.assertRaisesRegex(ValueError, "boundary"):
            projection.correction(a, np.zeros_like(a))

    def test_long_chain_closes_and_stops_at_ring_boundaries(self):
        nxt = projection.links([21, 25])
        aligned = np.ones(26, bool)
        aligned[[9, 10, 11, 22, 24]] = False
        group = projection.groups(nxt, aligned)
        fixed = np.zeros(26, bool)
        fixed[20] = True
        move = projection.tie(np.arange(26), group, np.ones(26), fixed)
        np.testing.assert_array_equal(move[:10], 0)
        np.testing.assert_array_equal(move[12:22], 0)
        np.testing.assert_array_equal(move[10:12], [10, 11])
        np.testing.assert_array_equal(move[22:], [23.5] * 4)
        with self.assertRaisesRegex(ValueError, "line"):
            projection.groups(nxt, np.ones(26, bool))

    def test_projection_does_not_bend_or_cross_fixed_points(self):
        g = rounded()
        a = np.zeros((256, 256), np.uint8)
        a[46:186, 30:170] = 255
        a[76:156, 55:145] = 0
        x = SimpleNamespace(e=variable(g), target=a, base={400: np.pad(a, 64)})
        guide = a.copy()
        guide[46:186, 28:30] = 255
        model = projection.Projection(x, guide)
        fixed = np.zeros(len(g.coordinates), bool)
        delta = model.move(0, fixed)
        self.assertLess(delta[0, 0], 0)
        fixed[0] = True
        for i in range(len(projection.STRENGTHS)):
            d = model.move(i, fixed)
            nxt = projection.links(g.endPtsOfContours)
            xy = np.asarray(g.coordinates)
            np.testing.assert_array_equal((d - d[nxt])[xy == xy[nxt]], 0)
            np.testing.assert_array_equal(d[fixed], 0)
            self.assertEqual(d[1, 0], 0)

    def test_reinterpolates_only_knots_whose_deltas_would_drift(self):
        g = rounded()
        e = variable(g)
        old = list(g.coordinates)
        saved = [list(v.coordinates) for v in e.moves]
        shifts = [expanded(g, v) for v in e.moves]
        d = np.zeros((len(g.coordinates), 2), dtype=int)
        self.assertIsNone(projection.translate(e, shifts, d))
        d[1, 1] = -120
        result = projection.translate(e, shifts, d)
        self.assertIsNotNone(result)
        self.assertEqual(old, list(g.coordinates))
        self.assertEqual([v.coordinates for v in e.moves], saved)
        self.assertEqual(g.endPtsOfContours, result.glyph.endPtsOfContours)
        self.assertEqual(g.flags, result.glyph.flags)
        for want, v in zip(shifts, result.moves, strict=True):
            self.assertIsNotNone(v.coordinates[1])
            np.testing.assert_allclose(expanded(result.glyph, v), want, atol=0.5)
        d[1, 0] = -80
        self.assertIsNone(projection.translate(e, shifts, d))

    def test_projection_joins_by_gid_and_rejects_missing_predictions(self):
        chunk = SimpleNamespace(gids=[9, 3])
        rows = [(chunk, {"pred": np.array([1, 2])})]
        with patch.object(refine.trials, "read", return_value=rows):
            self.assertEqual(refine.guidance(None, None, [3]), {3: 2})
            with self.assertRaisesRegex(ValueError, "Missing"):
                refine.guidance(None, None, [5])
        with (
            patch.object(refine.trials, "read", return_value=rows + rows),
            self.assertRaisesRegex(ValueError, "Duplicate"),
        ):
            refine.guidance(None, None, [9])
