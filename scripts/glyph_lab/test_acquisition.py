"""Regression tests for held-out rendering, sparse inputs and review decisions."""

import unittest

import numpy as np
from adaptive import mix, ranking, schedule, tiny
from grid_features import ORIGIN, candidates, integrate, quantize, segment
from identity import retention, rivals
from metrics import iou
from polish import pinned_planes
from quality import SIZES
from scale_collect import (
    AUX,
    PANELS,
    choose_levels,
    get_observations,
    necessary_pixels,
    subdivide,
)
from scale_data import INTERMEDIATE, crops
from variation import summarize
from voting import LEVELS


class RenderingTests(unittest.TestCase):
    def test_origin_and_direction(self):
        self.assertEqual(ORIGIN, 225.28125)
        ticks = np.array([-17, -2, 0, 2, 512, 1024])
        for s in [24, 27, 48, 128]:
            x = ticks / 8
            ax, u = quantize(x, s, False)
            ay, v = quantize(ORIGIN - x, s, True)
            scaled = np.array(
                [int(np.sign(t) * int(abs(t) * s / 32 + 0.5)) for t in ticks]
            )
            np.testing.assert_allclose(ax, scaled * 4 / s)
            np.testing.assert_allclose(ay, (round(0.88 * s * 64) - scaled) * 4 / s)
            np.testing.assert_array_equal(u + v, 0)

    def test_half_covered_axis_aligned_stem(self):
        # Full cells next to a subpixel vertical edge with exact 1/8 design-unit alignment.
        raw = np.zeros((1, 256, 256), np.uint8)
        raw[0, :, :9] = 255
        raw[0, :, 9] = 32
        s = 128
        patch, _, idx, area = crops(raw, s)
        features = integrate(raw, idx, patch, s)
        self.assertEqual(features.shape, (len(patch), 30))
        self.assertTrue(np.isfinite(features).all())
        raw[0, :, 9] = 0
        patch, _, idx, area = crops(raw, s)
        grid = integrate(raw, idx, patch, s)
        values = candidates(area[idx], grid)
        self.assertEqual(len(values), 128)
        np.testing.assert_allclose(values[1:-1, :], 128.0)
        with self.assertRaises(ValueError):
            integrate(raw, idx, patch[:3], s)

    def test_complementary_coverage(self):
        edge = np.array([0.125, 0.5, 0.75])
        a = segment(8.0, edge, True, 8.4, 256 / 48, 48, False)
        b = segment(8.0, 1 - edge, False, 8.4, 256 / 48, 48, False)
        for i in (0, 1):
            np.testing.assert_allclose(a[i] + b[i], 0.0, atol=1e-12)

    def test_resolution_controls_are_disjoint(self):
        from grid_data import SAMPLES, UNTOUCHED
        from scale_study import WIDE_GROUPS

        self.assertFalse(set(SAMPLES) & set(INTERMEDIATE))
        self.assertFalse(set(SAMPLES) & set(UNTOUCHED))
        active = [k for g in WIDE_GROUPS for k in g]
        self.assertEqual(len(active), len(set(active)))
        self.assertFalse(set(active) & set(UNTOUCHED))
        self.assertTrue(set(INTERMEDIATE) <= set(active))

    def test_nearest_outside_dictionary_by_exact_ink(self):
        rng = np.random.default_rng(1628)
        ref = rng.integers(0, 256, size=(15, 24, 24), dtype=np.uint8)
        ref[-2:] = ref[1]
        ref[0] = 0
        query = np.concatenate(
            [ref, rng.integers(0, 256, size=(43, 24, 24), dtype=np.uint8)]
        )
        ids = np.arange(len(query)) % len(ref)
        for i, (j, v, _) in enumerate(rivals(ref, query, ids)):
            a = [iou(x, query[i]) if k != ids[i] else -1 for k, x in enumerate(ref)]
            self.assertEqual(j, int(np.argmax(a)))
            self.assertAlmostEqual(v, max(a))

    def test_retention_excludes_indistinguishable_variants(self):
        a = np.array([[255, 0, 128]], np.uint8)
        b = np.array([[0, 255, 127]], np.uint8)
        z = summarize([retention(a, a, b), retention(a, b, a), retention(a, b, b)])
        self.assertEqual(z["distinguishable"], 2)
        self.assertEqual(z["variant_closer"], 1)
        self.assertEqual(z["default_closer"], 1)
        self.assertEqual(z["sign_retention"], 0.5)


class SparseTests(unittest.TestCase):
    def test_stable_ranks_and_exact_budget(self):
        matrix = np.ones((4, len(LEVELS)))
        ranks = ranking(matrix)
        np.testing.assert_array_equal(ranks.ravel(), np.arange(matrix.size))
        for t in range(ranks.size + 1):
            req = schedule(ranks, t)
            self.assertEqual(sum(map(len, req.values())), t)
        for t in (-1, ranks.size + 1):
            with self.assertRaises(ValueError):
                schedule(ranks, t)
        with self.assertRaises(ValueError):
            ranking(matrix * np.nan)

    def test_only_requested_measurements_are_consumed(self):
        raw = np.zeros((3, 256, 256), np.uint8)
        logits = {s: np.full((3, s, s), -1.0, dtype=np.float32) for s in LEVELS}
        idx = {s: np.array([j]) for j, s in enumerate(LEVELS)}
        data = {s: np.full((1, s, s), 127, np.uint8) for s in LEVELS}
        planes = mix(raw, logits, idx, data)
        self.assertIs(planes[256], raw)
        for j, s in enumerate(LEVELS):
            self.assertEqual(int(planes[s].sum()), s * s * 127)
            np.testing.assert_array_equal(planes[s][j], 127)
            self.assertTrue((logits[s] == -1).all())
        with self.assertRaises(ValueError):
            mix(raw, logits, idx, data | {256: raw})
        with self.assertRaises(ValueError):
            mix(
                raw,
                logits,
                idx | {24: np.array([0, 0])},
                data | {24: np.repeat(data[24], 2, axis=0)},
            )

    def test_extra_images_are_sparse_and_measured(self):
        primary = {s: np.ones((2, s, s), np.uint8) for s in SIZES}
        req = {s: np.array([], dtype=np.int64) for s in AUX}
        req[AUX[0]] = np.array([1])
        fetched = {s: np.full((len(ids), s, s), 9, np.uint8) for s, ids in req.items()}
        measured = get_observations(primary, req, fetched)
        self.assertEqual(set(measured[AUX[0]]), {1})
        self.assertFalse(measured[AUX[-1]])
        with self.assertRaises(ValueError):
            get_observations(primary, req | {AUX[0]: np.array([2])}, fetched)
        with self.assertRaises(ValueError):
            get_observations(
                primary,
                req,
                fetched | {AUX[1]: np.zeros((1, AUX[1], AUX[1]), np.uint8)},
            )

    def test_constraints_cycle_and_preserve_native(self):
        active = {s: np.ones(3, bool) for s in PANELS}
        union = set()
        for n in range(len(PANELS)):
            current = choose_levels(active, active, n)
            self.assertIn(256, current)
            self.assertTrue(set(SIZES) <= set(current))
            self.assertLessEqual(len(current), 8)
            union.update(current)
        self.assertEqual(union, set(PANELS))

    def test_keep_only_necessary_signs(self):
        a = np.zeros((20, 20), np.uint8)
        a[10:15, 3:7] = 255
        a[2, 15] = 128
        b = a.copy()
        b[10, 3] = 0
        b[2, 15] = 127
        self.assertEqual(necessary_pixels(a, b), [(2, 15)])
        self.assertTrue(tiny(a)[2, 15])
        self.assertFalse(tiny(a)[12, 5])
        q = {20: a[None]}
        p = {20: np.zeros((1, 20, 20), bool)}
        pinned_planes(q, {20: b[None]}, {20: np.array([True])}, p, margin=0.2)
        self.assertTrue(p[20][0, 2, 15])
        _, force = pinned_planes(q, q, {20: np.array([False])}, p, margin=2.0, band=0)[
            20
        ]
        self.assertGreater(force[0, 2, 15], 0)
        self.assertTrue(np.isnan(force[0, 12, 3]))

    def test_split_cubic_path_preserves_area(self):
        from fontTools.pens.areaPen import AreaPen
        from fontTools.svgLib.path import parse_path

        path = "M 12 90 C 10 200 500 450 300 40 L 130 20 Z"

        def area(p):
            pen = AreaPen()
            parse_path(p, pen)
            return pen.value

        result = subdivide(path, 256, 3)
        self.assertAlmostEqual(area(result), area(path), places=6)
        with self.assertRaises(ValueError):
            subdivide(path, 256, 0)


if __name__ == "__main__":
    unittest.main()
