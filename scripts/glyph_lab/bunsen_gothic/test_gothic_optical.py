"""Validate contour displacements and text-size safeguards on synthetic outlines."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

if __package__:
    from . import gothic_optical as optical
    from . import gothic_stability as stability
    from .gothic_collection import label_qa
    from .gothic_fit import compile_face
    from .gothic_quality import components, render
    from .gothic_screen import Enclosures, changes, observed, problem_areas
    from .test_gothic_axis import ring, variable
else:
    import gothic_optical as optical
    import gothic_stability as stability
    from gothic_collection import label_qa
    from gothic_fit import compile_face
    from gothic_quality import components, render
    from gothic_screen import Enclosures, changes, observed, problem_areas
    from test_gothic_axis import ring, variable


class OpticalTests(unittest.TestCase):
    def test_never_confuse_a_recovered_counter_with_a_lost_separator(self):
        self.assertTrue(stability.conflated([1, 2, 3], [4, 4, 5]))
        self.assertFalse(stability.conflated([1, 0, 3], [4, 4, 5]))
        self.assertFalse(stability.conflated([1, 1, 3], [2, 2, 3]))
        self.assertFalse(stability.conflated([1, 2, 3], [0, 0, 3]))

    def test_secondary_stress_is_scored_per_weight_and_kind(self):
        n = len(stability.PRIMARY) + len(stability.PROBES) + len(stability.ADDITIONAL)
        before = np.ones((3, n, 2), int)
        trial = before.copy()
        trial[1, 1, 0] = 0
        self.assertEqual(stability.score(before, trial), (4, 0))
        trial[2, -1, 0] = 0
        trial[2, -1, 1] = 2
        self.assertIsNone(stability.score(before, trial))
        trial[1, -2, 1] = 0
        self.assertIsNone(stability.score(before, trial))
        trial[2, -2, 1] = 0
        self.assertEqual(stability.score(before, trial), (4, 2))
        trial[1, 3, 1] = 2
        self.assertIsNone(stability.score(before, trial))

    def test_requested_size_cannot_mask_another_regression(self):
        old = np.full(18, 3)
        better = old.copy()
        better[2] = 1
        self.assertGreater(optical.rank(old, better), 0)
        better[17] = 4
        self.assertEqual(optical.rank(old, better), 0)
        self.assertEqual(optical.rank(old, old), 0)

    def test_collision_only_ignores_unmatched_areas(self):
        ids = np.array([0, 2, 2, 0, 3])
        self.assertEqual(changes(ids), (2, 1))
        self.assertEqual(problem_areas(ids).tolist(), [True, True, True, True, False])
        self.assertEqual(
            problem_areas(ids, True).tolist(), [False, True, True, False, False]
        )
        self.assertEqual(changes(np.empty(0, np.int32)), (0, 0))

    def test_fractional_stress_leaves_default_pixel_phase_unchanged(self):
        face = compile_face([ring(300)])
        ref = Enclosures(render(face, 1, pad=64), 290)
        for size in (16, 32, 64):
            initial = render(face, 1, size, pad=size // 4)
            old = ref.measure(
                components(initial, True)[0],
                round(face.size.ascender / 64) + size // 4,
                256 // size,
            )
            self.assertEqual(changes(observed(ref, face, 1, size)), old)
            for dx, dy in ((21, 0), (0, 32), (-21, 16)):
                self.assertEqual(changes(observed(ref, face, 1, size, dx, dy)), (0, 0))
            np.testing.assert_array_equal(initial, render(face, 1, size, pad=size // 4))

    def test_apply_ink_correction_to_selected_inner_ring_only(self):
        source = render(compile_face([ring(200)]), 1, pad=64)
        ref = Enclosures(source, 290)
        g = ring(132)
        reg = render(compile_face([g]), 1, pad=64)
        shift = optical.correction(g, reg, ref, np.array([True]), False)
        self.assertIsNotNone(shift)
        np.testing.assert_array_equal(shift[:4], np.zeros((4, 2)))
        self.assertLess(shift[4, 0], 0)
        self.assertGreater(shift[6, 0], 0)
        self.assertLessEqual(np.max(np.abs(shift)), 8 * 2.1)
        self.assertIsNone(optical.correction(g, reg, ref, np.array([False]), False))
        self.assertEqual(optical.clearance(10, 10, 0.83), 0.0)

    def test_fitted_masks_cannot_be_missing_or_duplicated(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaisesRegex(ValueError, "Missing"):
                optical.targets(root, [8])
            for d in ("fits", "rescues"):
                (root / d).mkdir()
                np.savez(
                    root / d / "general-plain.npz",
                    gids=[8],
                    masks=np.ones((1, 256, 256), np.uint8),
                )
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                optical.targets(root, [8])

    def test_idempotent_names_after_multiple_passes(self):
        with variable() as f:
            f["name"].setName("Version 0.22.0", 5, 3, 1, 1033)
            label_qa(f, 0)
            label_qa(f, 0)
            self.assertEqual(f["name"].getDebugName(5), "Version 0.22.0; QA")


if __name__ == "__main__":
    unittest.main()
