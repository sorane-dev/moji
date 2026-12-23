"""Test safety properties with known masks, no fonts or trained checkpoints."""

import unittest

import numpy as np
import torch
from confidence import fit, policies, risk_features
from damage_data import damage
from damage_study import gate, local_mix
from fault_audit import coordinates
from fault_net import Locator, labels, predict, rates, threshold
from master_fine import combine, goals, spurious
from master_net import critical_loss
from omission_audit import metrics
from omission_data import COPIES, FOLDS, edges, indices, partition, remove, samples
from omission_net import location_loss, operating_points
from quality import SIZES
from raster_bridge import high_signs
from raster_net import Restore
from raster_net import predict as restore
from voting import LEVELS


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.clean = np.zeros((4, 128, 128), np.uint8)
        self.altered = self.clean.copy()
        self.clean[0, 8, 8:13] = 128
        self.altered[1, 7, 0:6] = 255
        self.clean[2, 0, 0:7] = 127
        self.clean[3, 0, 0:4] = 255
        self.target = labels(self.clean, self.altered)

    def test_signed_tiles_and_strict_visibility(self):
        self.assertEqual(self.target.dtype, np.uint8)
        self.assertEqual(self.target[0, 0, 1, 1], 5)
        self.assertEqual(self.target[1, 1, 0, 0], 6)
        self.assertEqual(self.target[2].sum(), 0)
        self.assertEqual(self.target[3].sum(), 4)
        with self.assertRaises(ValueError):
            labels(self.clean[:1], self.altered)
        with self.assertRaises(ValueError):
            labels(self.clean, self.altered.astype(float))

    def test_threshold_ties_are_conservative(self):
        negatives = np.r_[np.zeros(97), [1.0, 2.0, 2.0]]
        self.assertEqual(threshold(negatives, 0.01), 2)
        self.assertEqual(threshold(negatives, 0.02), 1)
        self.assertEqual(threshold(negatives, 0.0), 2)
        for bad in [np.array([]), np.array([np.nan]), np.ones((2, 3))]:
            with self.assertRaises(ValueError):
                threshold(bad)

    def test_flag_requires_correct_polarity_and_position(self):
        a = np.zeros_like(self.target, dtype=np.float32)
        b = a.copy()
        b[0, 0, 1, 1] = 9
        b[1, 0, 0, 0] = 9
        got = rates(a, b, self.target, np.array(["loss", "extra", "end", "loss"]))
        self.assertEqual(got["false_positive"], 0)
        self.assertEqual(got["cases"]["all"]["flagged"], 2)
        self.assertEqual(got["cases"]["all"]["localized"], 1)
        self.assertEqual(got["cases"]["extra"]["flagged_local"], 0)
        valid = np.array([False, True, True, True])
        out = metrics(
            a,
            b,
            self.target,
            np.array([True, True, False, False]),
            valid,
            np.ones(4, bool),
            0.0,
        )
        self.assertEqual(out["clipped"], 1)
        self.assertEqual(out["eligible"], 1)
        self.assertEqual(out["new_at_change"], 0)
        self.assertAlmostEqual(
            operating_points(a, b[:2], self.target[:2])["grade"], 0.5
        )

    def test_omit_reproducible_and_component_safe(self):
        strokes = ["99:0:0:0:0:200:200:u6728"] + [
            f"1:0:0:{i}:1:40:150" for i in range(10)
        ]
        p = "$".join(strokes)
        seq = samples(p, np.random.default_rng(725))
        self.assertEqual(len(set(seq)), COPIES)
        for index in seq:
            self.assertNotEqual(index, 0)
            self.assertEqual(
                remove(p, index).split("$"), strokes[:index] + strokes[index + 1 :]
            )
        with self.assertRaises(ValueError):
            remove(p, 0)
        plain = "$".join(strokes[1:])
        self.assertEqual(damage(plain, "loss", 991), damage(plain, "loss", 991))
        self.assertEqual(damage(plain, "intact", 7), plain)

    def test_alias_groups_and_calibration_never_meet(self):
        # Two reference aliases and a third alias via the other side.
        rng = np.random.default_rng(58)
        a = rng.integers(0, 255, (21, 16, 16), dtype=np.uint8)
        b = rng.integers(0, 255, a.shape, dtype=np.uint8)
        a[18] = a[0]
        b[19] = b[18]
        self.assertIn((0, 18), set(edges(a)))
        assignment, merged = partition([a, b], [i % 4 == 1 for i in range(len(a))])
        self.assertEqual(len(set(assignment[[0, 18, 19]])), 1)
        doc = {
            "fold": assignment.tolist(),
            "merged": merged,
            "eligible": np.ones((COPIES, len(a)), bool),
            "valid": [True] * len(a),
        }
        seen = []
        for k in range(FOLDS):
            train, val, test = indices(doc, k)
            sets = (set(train[:, 1]), set(val), set(test))
            self.assertEqual(sum(map(len, sets)), len(set.union(*sets)))
            self.assertTrue((train[:, 0] != 0).all())
            seen.extend(test)
        self.assertEqual(sorted(seen), list(range(len(a))))
        doc["fold"][0] = (doc["fold"][0] + 1) % FOLDS
        with self.assertRaises(ValueError):
            indices(doc, 0)

    def test_blind_path_cannot_see_the_guide(self):
        net = Locator("blind").eval()
        a = predict(net, (self.clean, self.clean, self.clean))
        b = predict(net, (self.clean, self.altered, self.altered))
        np.testing.assert_array_equal(a, b)
        d = torch.from_numpy(np.concatenate([a, a[:2]])).requires_grad_()
        y = torch.from_numpy(
            np.concatenate([self.target, np.zeros_like(self.target[:2])])
        ).float()
        loss = location_loss(d, y, 4)
        loss.backward()
        self.assertTrue(torch.isfinite(d.grad).all())
        self.assertEqual(len(coordinates(a)), 3)

    def test_local_gate_cannot_touch_distant_ink(self):
        alpha = gate(self.clean, self.altered, 200)
        out = local_mix(self.clean, self.altered, alpha)
        np.testing.assert_array_equal(out[0], self.clean[0])
        self.assertGreater(out[1, 7, 1], 200)
        self.assertEqual(alpha[1, 8, 9], 0.0)


class OtherPredictors(unittest.TestCase):
    def test_ensemble_no_byte_wrap_and_protection_is_local(self):
        logits = {s: np.full((2, s, s), -12.0, np.float32) for s in SIZES}
        for v in logits.values():
            v[0, 4, 4] = -0.7
            v[0, 5, 7] = -0.7
            v[0, 5, 8] = 2.0
            v[1, 4, 5] = -1.0
        x = np.full_like(logits[256], 255, dtype=np.uint8)
        level, est = combine((x, logits), (x, logits))
        np.testing.assert_array_equal(level, 255)
        base = goals(level, est)
        protect = goals(level, est, True)
        for s in SIZES:
            self.assertLess(base[s][0, 4, 4], 128)
            self.assertGreaterEqual(protect[s][0, 4, 4], 128)
            self.assertLess(protect[s][0, 5, 7], 128)
            self.assertLess(protect[s][1, 4, 5], 128)
            self.assertEqual(np.count_nonzero(protect[s] != base[s]), 1)
        self.assertTrue(all(c == 1 for c in spurious(base, protect).values()))

    def test_tiny_dot_gradient_ignores_crop_borders(self):
        truth = torch.zeros((1, 1, 12, 12))
        truth[0, 0, 4, 4] = truth[0, 0, 0, 0] = 1.0
        signs = torch.zeros_like(truth, requires_grad=True)
        critical_loss(signs, truth).backward()
        self.assertLess(signs.grad[0, 0, 4, 4].item(), 0.0)
        self.assertEqual(float(signs.grad[0, 0, 0, 0]), 0.0)

    def test_measured_low_resolution_inputs_stay_locked(self):
        old = np.zeros((1, 256, 256), np.uint8)
        new = (
            old.copy(),
            np.zeros_like(old, dtype=float),
            None,
            np.ones((1, 128, 128)),
        )
        source = np.full((1, 128, 128), 27, np.uint8)
        for method in ("transferred", "joint", "blend"):
            _, native, half = high_signs("ft128", source, old, new, method)
            np.testing.assert_array_equal(half, source)
            if method == "joint":
                np.testing.assert_array_equal(native, 128)
        self.assertTrue(
            (high_signs("editor128", source, old, new, "joint")[-1] == 255).all()
        )

    def test_subpixel_identity_with_zero_residual(self):
        net = Restore(4, 1)
        for p in net.parameters():
            p.data.zero_()
        rng = np.random.default_rng(193)
        x = rng.integers(0, 256, size=(1, 128, 128), dtype=np.uint8)
        hi, _, lo, _ = restore(net, x, "ft128")
        np.testing.assert_array_equal(lo, x)
        np.testing.assert_array_equal(hi, np.repeat(np.repeat(x, 2, axis=1), 2, axis=2))
        np.testing.assert_array_equal(restore(net, hi, "editor256")[0], hi)
        with self.assertRaises(ValueError):
            restore(net, x, "editor256")

    def test_calibrated_risk_is_ordered_and_finite(self):
        values = []
        for s in LEVELS:
            level = np.full((2, s, s), -15.0, np.float32)
            level[0, 5, 5] = -0.7
            values.append(risk_features(level, np.zeros_like(level), s))
        x = np.stack(values, axis=1)
        y = np.zeros((2, 3, 2), int)
        y[0, :, 0] = 1
        for v in policies(x, fit(x, y)).values():
            self.assertTrue((v[0] > v[1]).all())
            self.assertTrue(np.isfinite(v).all())


if __name__ == "__main__":
    unittest.main()
