"""Require a smoothing change to preserve the same stems in every condition."""

from __future__ import annotations

import unittest
from unittest.mock import patch

import numpy as np

if __package__:
    from . import gothic_curve_filter as gate
else:
    import gothic_curve_filter as gate


class CurveFilterTests(unittest.TestCase):
    def test_support_is_relative_to_the_larger_population(self):
        for a, b in [(100, 96), (96, 100)]:
            self.assertEqual(gate.warning([a, b, 94, 5, 3, 4, 2]), "support")
            self.assertIsNone(gate.warning([a, b, 95, 5, 3, 4, 2]))
        self.assertEqual(gate.warning(np.zeros(7)), "support")

    def test_a_gain_in_one_measure_cannot_cancel_damage_to_the_other(self):
        self.assertEqual(gate.warning([8, 8, 8, 2, 5, 3, 2]), "width")
        self.assertEqual(gate.warning([8, 8, 8, 2, 5, 1, 6]), "turn")
        self.assertIsNone(gate.warning([8, 8, 8, 2, 5, 2 + 1.0e-10, 5]))

    def test_broken_measurements_fail_closed(self):
        for row in (
            [8, 8, 9, 2, 5, 1, 3],
            [8, 8, 8, 2, 5, 1, -1],
            [8, 8, 8, 2, 5, np.nan, 3],
            [8, 8, 8],
        ):
            with self.assertRaises(ValueError):
                gate.warning(row)

    def test_regular_gid_and_subset_index_stay_distinct(self):
        images = []
        bad = [False]

        def sample(f, gid, n):
            images.append((f, gid, n))
            return f, gid, n

        def contrast(left, right):
            (src, weight), gid, n = left
            self.assertEqual((src, gid), ("font", 207))
            self.assertEqual(right, (("subset", weight), 3, n))
            worse = bad[0] and weight == 300 and n == 192
            return [8, 8, 8, 1, 1, 1, 2 if worse else 0]

        with (
            patch.object(gate, "face", lambda p, w: (p, w)),
            patch.object(gate, "render", sample),
            patch.object(gate, "compare", contrast),
        ):
            item = ("font", "subset", 207, 3)
            self.assertEqual(gate.inspect(item), (207, None))
            self.assertEqual(len(images), 12)
            self.assertEqual(
                {(f[1], n) for f, _, n in images},
                {(w, n) for w in (300, 400, 700) for n in (192, 384)},
            )
            bad[0] = True
            self.assertEqual(gate.inspect(item), (207, "300_192_turn"))

    def test_only_accepted_mj_curve_edits_can_be_reconsidered(self):
        one = {"tangents": {"300": [], "400": [], "700": []}}
        review = {"records": {"2": one, "4": one}, "failed": {"4": ["lost"]}}
        meta = {"index": 0, "placement": "fixed-origin", "gids": [2]}
        self.assertEqual(gate.candidates(meta, review, 5), [2])
        for change in [
            {"index": 1},
            {"placement": "fixed-bounds"},
            {"gids": [2, 2]},
            {"gids": [4]},
            {"gids": [1]},
            {"gids": [5]},
            {"gids": []},
        ]:
            with self.assertRaises(ValueError):
                gate.candidates({**meta, **change}, review, 5)
