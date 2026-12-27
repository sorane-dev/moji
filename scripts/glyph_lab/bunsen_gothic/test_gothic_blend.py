"""Exercise teacher-free routing between sibling Gothic predictors."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

if __package__:
    from . import gothic_bench as bench
    from . import gothic_corridors as gaps
    from .test_gothic_contacts import strokes
else:
    import gothic_bench as bench
    import gothic_corridors as gaps
    from test_gothic_contacts import strokes


class MixedTests(unittest.TestCase):
    def test_wide_checkpoint_uses_its_own_architecture(self):
        x = np.zeros((3, 256, 256), np.uint8)
        seen = []

        def render(model, a, *, wide, **kwargs):
            seen.append((model, wide))
            return np.full_like(a, model)

        with patch.object(bench, "run_glyph_transfer", side_effect=render):
            out = bench.predict([180, 220], x, blend=(240, 0.25))
            np.testing.assert_array_equal(out, np.full_like(x, 210))
            self.assertEqual(seen, [(180, False), (220, False), (240, True)])
            with self.assertRaisesRegex(ValueError, "wide"):
                bench.predict([180], x, wide=True, blend=(240, 0.25))
            with self.assertRaisesRegex(ValueError, "weight"):
                bench.predict([180], x, blend=(240, 1.0))

    def test_component_ids_do_not_affect_the_decision(self):
        self.assertEqual(bench.grouping([0, 9, 10, 9]), bench.grouping([0, 2, 1, 2]))
        self.assertNotEqual(
            bench.grouping([0, 9, 10, 9]), bench.grouping([0, 9, 10, 10])
        )
        a = strokes()
        b = a.copy()
        b[110:113, 60:80] = 255
        self.assertTrue(bench.preserves(a, a, a, a))
        self.assertFalse(bench.preserves(a, a, a, b))
        self.assertFalse(bench.preserves(a, b, b, a))

    def test_empty_or_isolated_strokes_do_not_train_a_classifier(self):
        a = strokes()
        self.assertEqual(gaps.datum((a * 0, a)), [])
        a[100, 40:150] = 255
        self.assertIsNone(gaps.regions(a))
        with self.assertRaisesRegex(ValueError, "class"):
            empty = np.zeros((3, gaps.N_FEATURES + 1), np.float32)
            gaps.train(empty, empty)

    def test_only_close_pairs_contribute_labels(self):
        a = strokes()
        a[80, 95] = 255
        b = a.copy()
        b[110:113, 60:80] = 255
        yes = gaps.datum((a, a))
        no = gaps.datum((a, b))
        self.assertEqual(len(yes), 1)
        self.assertEqual(len(yes[0]), gaps.N_FEATURES + 1)
        self.assertEqual(yes[0][:-1], no[0][:-1])
        self.assertEqual((yes[0][-1], no[0][-1]), (1, 0))
        missing = a.copy()
        missing[:, 76:90] = 0
        self.assertEqual(gaps.datum((a, missing)), [])
        _, pairs = gaps.regions(a)
        self.assertFalse(gaps.pressure(a.shape, pairs, [1.0], [1, 2, 3]).any())
        self.assertFalse(gaps.pressure(a.shape, pairs, [0.94], [1, 1, 3]).any())
        self.assertGreater(
            gaps.pressure(a.shape, pairs, [0.99], [1, 1, 3])[70, 72:75].max(), 0
        )
        self.assertTrue(gaps.separates(np.array([1, 1, 3]), np.array([2, 3, 4])))
        self.assertFalse(gaps.separates(np.array([1, 1, 1, 2]), np.array([1, 2, 3, 3])))
        self.assertFalse(gaps.separates(np.array([1, 1, 3]), np.array([1, 0, 3])))

    def test_stale_feature_table_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.npz"
            np.savez_compressed(path, meta="{}")
            with self.assertRaisesRegex(ValueError, "Stale"):
                gaps.validate_features(path)


if __name__ == "__main__":
    unittest.main()
