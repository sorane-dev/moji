"""Intersections must be rotation invariant and preserve each master's wall motion."""

from __future__ import annotations

import unittest

import numpy as np

if __package__:
    from . import gothic_turns as turns
else:
    import gothic_turns as turns


def bevel():
    points = np.array(
        [[0, 4], [0, 26], [4, 30], [28, 30], [32, 26], [32, 4], [28, 0], [4, 0]], float
    )
    motion = np.zeros((2, 8, 2))
    motion[:, 1] = [[-5, 1], [7, 3]]
    motion[:, 2] = [[2, 4], [1, -3]]
    return turns.Part(points, np.ones(8, np.uint8), motion)


class TurnTests(unittest.TestCase):
    def test_intersection_across_boundary_and_two_master_offsets(self):
        old = bevel()
        opts = turns.corners(old)
        self.assertEqual(len(opts), 4)
        part = turns.reshape(old, opts, turns.SPECS[0])
        np.testing.assert_allclose(part.points, [[0, 0], [0, 30], [32, 30], [32, 0]])
        np.testing.assert_array_equal(part.shifts[:, 1], [[-5, 4], [7, -3]])
        self.assertIsNone(turns.reshape(old, opts, turns.SPECS[-1]))
        self.assertFalse(turns.corners(part))
        np.testing.assert_array_equal(old.points, bevel().points)
        np.testing.assert_array_equal(old.shifts, bevel().shifts)

    def test_translated_oblique_with_offcurve_bevel(self):
        base = bevel()
        offset = [40, -12]
        rotation = np.array([[0.6, -0.8], [0.8, 0.6]])
        points = np.insert(base.points, 2, [1, 29], axis=0)
        tags = np.insert(base.flags, 2, 0)
        motion = np.insert(base.shifts, 2, 0.0, axis=1)
        turned = turns.Part(points @ rotation + offset, tags, motion @ rotation)
        part = turns.reshape(turned, turns.corners(turned), turns.SPECS[2])
        np.testing.assert_allclose(
            part.points,
            np.array([[0, 0], [0, 30], [32, 30], [32, 0]]) @ rotation + offset,
        )
        np.testing.assert_allclose(
            part.shifts[:, 1], np.array([[-5, 4], [7, -3]]) @ rotation
        )
        np.testing.assert_array_equal(part.flags, 1)

    def test_parallel_and_short_unsupported_edges_stay_unchanged(self):
        old = bevel()
        old.points[0] = old.points[1]
        for _, ids, *_ in turns.corners(old):
            # A repeated vertex can be inside an arc but cannot define its tangent.
            self.assertNotEqual(ids[0], 1)
            self.assertNotEqual(ids[-1], 0)
        old.points[:] = 0
        self.assertFalse(turns.corners(old))
        old.flags[:] = 0
        self.assertFalse(turns.corners(old))

    def test_distorted_reference_counter_cannot_be_reshaped_as_a_terminal(self):
        diamond = np.array([[3, 9], [9, 3], [14, 8], [8, 15]])
        box = [np.array([[2, 2], [16, 16]])]
        self.assertTrue(turns.protected(diamond, box))
        self.assertFalse(turns.protected(diamond[::-1], box))
        self.assertFalse(turns.protected(diamond + 14, box))
        self.assertFalse(turns.protected(diamond * 4, box))
        self.assertFalse(turns.protected(diamond, []))

    def test_extra_angles_cannot_hide_uneven_width_or_excess_ink(self):
        a = np.array([0.56, 6.0, 8.0, 0.3, 14.0, 0.01, 0.2])
        b = np.array([0.57, 6.6, 8.4, 0.294, 14.0, 0.01, 0.2])
        self.assertGreater(turns.rank(a, b, b), 0.0)
        for j, v in ((2, 8.05), (3, 0.311), (6, 0.21)):
            x = b.copy()
            x[j] = v
            self.assertIsNone(turns.rank(a, x, b))


if __name__ == "__main__":
    unittest.main()
