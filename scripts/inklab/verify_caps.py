"""Checks on inverse sampling, cap framing and exact subcurve restriction."""

import unittest

import numpy as np

from atlas_data import signed_area
from cap_survey import Track, boundaries, tips
from cap_graft import point, preserved, fresh, patch
from cap_data import canonical
from cap_revise import simple


class Endings(unittest.TestCase):
    def test_chains(self):
        ink = np.zeros((14, 14), np.uint8)
        ink[1:7, 1:7] = 255
        ink[7:10, 7:10] = 255
        ink[3:5, 3:5] = 0
        outer, white = boundaries(ink)
        self.assertLess(signed_area(outer), 0.0)
        self.assertGreater(signed_area(white), 0.0)
        self.assertAlmostEqual(signed_area(white), 3.5)
        self.assertEqual(boundaries(ink * 0), [])

    def test_curve(self):
        p = np.random.default_rng(3841).normal(size=(8, 3, 2))
        for a, b in [(1.76, 2.15), (0.12, 1.0), (1.0, 5.6), (4.0, 5.0), (6.76, 9.62)]:
            restricted = preserved(p, a, b)
            end = point(p, b)[0]
            joined = np.concatenate([restricted, np.broadcast_to(end, (1, 3, 2))], 0)
            edges = [a, *[float(i) for i in range(12) if a < i < b], b]
            for i, (u, v) in enumerate(zip(edges[:-1], edges[1:], strict=True)):
                for s in [0.0, 0.22, 0.55, 0.93, 1.0]:
                    q = point(p, u + (v - u) * s)[0]
                    np.testing.assert_allclose(q, point(joined, i + s)[0], atol=1e-11)

    def test_splice(self):
        rectangle = np.array([[29.0, 28.0], [29.0, 97.0], [43.0, 97.0], [43.0, 28.0]])
        v = (np.roll(rectangle, -1, 0) - rectangle) / 3
        x = np.stack([rectangle, rectangle + v, rectangle + 2 * v], 1)
        track = Track.make(x)
        caps = tips(track)
        self.assertEqual(len(caps), 2)
        cap = caps[0]
        z = canonical(cap)
        self.assertTrue(simple(z))
        q = np.linspace(0.0, np.pi, len(z))
        rounded = np.column_stack([-0.5 * np.cos(q), np.sin(q)])
        section = fresh(x, track, cap, rounded)
        self.assertIsNotNone(section)
        y = patch(x, [section])
        self.assertGreater(len(y), 4)
        first = y[0, 1] - y[0, 0]
        last = y[0, 0] - y[-1, 2]
        self.assertGreater(first @ last, 0.0)
        self.assertAlmostEqual(first[0] * last[1] - first[1] * last[0], 0.0)
        self.assertIsNone(patch(x, [section, section]))


if __name__ == "__main__":
    unittest.main()
