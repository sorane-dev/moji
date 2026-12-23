"""Tests of local geometry, scale isolation and measured-only acceptance."""

import unittest
from unittest.mock import patch

import numpy as np
from display_fit import flat_proposals
from fontTools.pens.areaPen import AreaPen
from fontTools.svgLib.path import parse_path
from grid_features import quantize
from infill_data import fetch
from large_input import coarse, detail, exact
from large_input_fit import check, impose
from outline_lattice import (
    coords,
    outer,
    project,
    project_local,
    q,
    reversals,
    rings,
    string,
)
from precision import SIZE, pieces
from proof import acquired_sizes
from scale_collect import PANELS, advance, groups


def signed_area(svg):
    pen = AreaPen()
    parse_path(svg, pen)
    return pen.value


class LatticeTests(unittest.TestCase):
    def test_origin_and_explicit_close(self):
        path = "M 25 0 L 200 5 C 300 10 500 50 500 110 L 25 0 Z"
        ops, a = coords(path)
        self.assertEqual(ops, [("M", 1), ("L", 1), ("C", 3), ("Z", 0)])
        self.assertEqual(a[0].tolist(), [5, -492])
        back = string(ops, a)
        self.assertAlmostEqual(signed_area(path), signed_area(back))
        np.testing.assert_array_equal(coords(back)[1], a)
        with self.assertRaises(ValueError):
            string(ops, a[:-1])

    def test_projection_intersection(self):
        start = np.arange(-320, 320).reshape(-1, 2)
        goal = start + np.array([9, -12])
        for sizes in [(16,), (16, 20), (24, 28, 40), (128, 512)]:
            result = project(start, goal, sizes)
            for s in sizes:
                np.testing.assert_array_equal(q(start, s), q(result, s))
            self.assertTrue(np.all(abs(goal - result) <= abs(goal - start)))
            self.assertTrue(
                np.logical_or.reduce(
                    [
                        q(start, s) != q(result + np.sign(goal - result), s)
                        for s in sizes
                    ]
                ).all()
            )
        with self.assertRaises(ValueError):
            project(start, goal.astype(float), (16,))
        local = project_local(start, goal, {16: np.arange(4), 128: np.arange(3, 6)})
        np.testing.assert_array_equal(local[:3], project(start[:3], goal[:3], (16,)))
        np.testing.assert_array_equal(local[3:6], start[3:6])
        np.testing.assert_array_equal(local[6:], goal[6:])

    def test_reversal_and_nested_ring(self):
        base = "M50 50 L800 50 L800 800 L50 800Z"
        counter = "M200 200 L200 400 L400 400 L400 200Z"
        path = base + counter
        self.assertTrue(outer(rings(path), 0))
        self.assertFalse(outer(rings(path), 1))
        a, b, c = reversals(path)
        self.assertEqual(a, path)
        self.assertAlmostEqual(
            signed_area(b), -signed_area(base) + signed_area(counter)
        )
        self.assertAlmostEqual(signed_area(c), signed_area(base) - signed_area(counter))
        with self.assertRaises(ValueError):
            rings("M 0 0 L4 5")

    def test_only_split_near_evidence(self):
        path = "M500 280 C4500 300 9300 280 19800 290 L19800 1100 L500 1100Z"
        away = pieces(path, SIZE, 4.0, [(24, 0, 23)])
        here = pieces(path, SIZE, 4.0, [(24, 23, 10)])
        self.assertEqual(away.count("C"), 1)
        self.assertGreater(len(here), len(away))
        self.assertAlmostEqual(signed_area(path), signed_area(here), places=5)
        with self.assertRaises(ValueError):
            pieces(path, SIZE, -1, [])

    def test_display_candidates_are_nearly_horizontal_only(self):
        path = "M5 50 L 16005 55 L18005 5000 L 100 3000Z"
        options = list(flat_proposals(path))
        self.assertTrue(options)
        a = coords(path)[1]
        for trial in options:
            b = coords(trial)[1]
            np.testing.assert_array_equal(a[:, 0], b[:, 0])
            np.testing.assert_array_equal(a[2:], b[2:])
            self.assertEqual(b[0, 1], b[1, 1])
        self.assertFalse(list(flat_proposals("M 0 0 L10000 3000 L1000 9999 Z")))

    def test_fine_observable_sets(self):
        plan = {
            "profiles": {
                "fine1": [512],
                "fine2": [24, 512],
                "fine5": [24, 48, 128, 256, 512],
            },
            "untrained": [26, 30],
        }
        for mode in plan["profiles"]:
            seen, blind = acquired_sizes(mode, plan)
            self.assertFalse(set(seen) & set(blind))
            self.assertIn(512, seen)
            self.assertEqual(seen, plan["profiles"][mode])


class IndependenceTests(unittest.TestCase):
    def test_neighbour_cannot_displace_an_active_constraint(self):
        keys = [s for s in PANELS if s != 256]
        flags = {s: np.zeros(4, bool) for s in PANELS}
        pins = {s: np.zeros((4, 1, 1), bool) for s in PANELS}
        for k, s in enumerate(keys):
            flags[s][0] = k < 6
            pins[s][1] = k >= 6
            flags[s][2] = True
            flags[s][3] = k == 0
        for turn in range(4):
            seen = set()
            for levels, ids in groups(pins, flags, turn):
                self.assertLessEqual(len(levels), 8)
                self.assertEqual(levels[0], 256)
                self.assertFalse(seen.intersection(ids))
                seen.update(ids)
                for j in ids:
                    if j == 2:
                        continue
                    self.assertTrue(
                        all(
                            s in levels for s in keys if flags[s][j] or pins[s][j, 0, 0]
                        )
                    )
            self.assertEqual(seen, set(range(4)))

    def test_finite_residuals_and_pins_same_alone_or_with_other_glyphs(self):
        ids = np.arange(3)
        observed = {s: {} for s in PANELS}
        images = {s: np.zeros((3, s, s), np.uint8) for s in PANELS}
        flags = {s: np.zeros(3, bool) for s in PANELS}
        for j in ids:
            for k, s in enumerate(PANELS):
                if s == 256 or (k + j) % 2:
                    observed[s][j] = images[s][j].copy()
                    if s != 256:
                        observed[s][j][2, 2] = 199
                        flags[s][j] = True

        def run(idx):
            memo = {}

            def update(batch, grid, fields, **kwargs):
                for j, key in enumerate(batch["paths"]):
                    memo[key] = {
                        s: (w, m[j].copy())
                        for s, (w, m) in fields.items()
                        if np.isfinite(m[j]).any()
                    }
                return batch

            batch = {"side": SIZE, "paths": list(map(str, idx))}
            pins = {s: np.zeros_like(z[idx], bool) for s, z in images.items()}
            with patch("scale_collect.update", update):
                answer = advance(
                    batch,
                    idx,
                    {s: z[idx] for s, z in images.items()},
                    {s: z[idx] for s, z in flags.items()},
                    pins,
                    observed,
                    0,
                    0,
                )
            self.assertEqual(answer, batch)
            return memo, pins

        all_at_once, pins = run(ids)
        for i in ids:
            alone, frozen = run(np.array([i]))
            a, b = alone[str(i)], all_at_once[str(i)]
            self.assertEqual(set(a), set(b))
            for s in a:
                self.assertEqual(a[s][0], b[s][0])
                np.testing.assert_array_equal(a[s][1], b[s][1])
            for s in PANELS:
                np.testing.assert_array_equal(frozen[s][0], pins[s][i])

    def test_fine_edge_area(self):
        tile = np.zeros((1, 512, 512), np.uint8)
        tile[:, :, :13] = 255
        tile[:, :, 13] = 128
        small = coarse(tile)
        self.assertEqual(small[0, 0, 6], 192)
        for s in (16, 24, 37, 48, 128, 256):
            avg = exact(tile, s)
            self.assertAlmostEqual(float(avg.mean()), float(tile.mean()), places=4)
            idx = tuple(np.array([i]) for i in (0, 0, 0))
            self.assertEqual(detail(tile, idx, s).shape, (1, 30))
        ticks = np.arange(-24, 26)
        expected = np.sign(ticks) * np.floor((abs(ticks) * 19 + 16) / 32)
        values, _ = quantize(ticks / 4, 19, False, 512)
        np.testing.assert_allclose(values, expected * 8 / 19)

    def test_single_observation_refuses_extra_truth(self):
        one = np.zeros((1, 512, 512), np.uint8)
        self.assertEqual(check({512: one}, "fine1"), 1)
        with self.assertRaises(ValueError):
            check({512: one, 24: one[:, :24, :24]}, "fine1")
        levels = impose(
            np.array([120, 128, 99, 245], np.uint8), np.array([0, -1, -2, 1])
        )
        self.assertEqual(levels.tolist(), [128, 127, 99, 245])

    def test_infill_uses_registered_observed_view(self):
        shape = (2, 128, 128)
        base = {
            k: np.full(shape, i + 1, np.uint8)
            for i, k in enumerate(("edited", "ref", "warped"))
        }
        extra = {
            "changed": np.full((2, *shape), 21, np.uint8),
            "aligned": np.full((2, *shape), 44, np.uint8),
        }
        sample = fetch(base, extra, np.array([[-1, 0], [1, 1]]))
        self.assertEqual(sample["warped"][:, 5, 5].tolist(), [3, 44])
        self.assertEqual(sample["edited"][:, 5, 5].tolist(), [1, 21])
        self.assertEqual(sample["emphasis"][:, 5, 5].tolist(), [0, 20])
        np.testing.assert_array_equal(sample["target"], base["edited"])


if __name__ == "__main__":
    unittest.main()
