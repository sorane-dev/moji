"""Matched budgets, registered pairs and common margins for sampling-phase training."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

if __package__:
    from . import gothic_joint as joint
    from .gothic_data import digest, save
else:
    import gothic_joint as joint
    from gothic_data import digest, save


class JointTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.dataset()

    def dataset(self, duplicate=False):
        sets = {}
        for j, name in enumerate(joint.SPLITS):
            d = self.data / name
            d.mkdir(exist_ok=True)
            rowids = [0 if duplicate else 1 + 4 * j, 2 + 4 * j, 3 + 4 * j, 4 + 4 * j]
            save(d / "rows.json", [{"id": i, "radical": 2} for i in rowids])
            for n, file in enumerate(("input.raw", "target.raw", "mj.raw")):
                x = np.zeros((4, 256, 256), np.uint8)
                x[:, 100, 175] = np.arange(4) + 1 + 4 * j + 20 * n
                x[3 - j, -3, 35] = 1 if n == 1 else 0
                x[j, 20, 2] = 1 if n == 0 else 0
                x.tofile(d / file)
            sets[name] = {"count": 4, "files": {p.name: digest(p) for p in d.iterdir()}}
        save(self.data / "manifest.json", {"sets": sets, "size": 256})

    def test_same_indices_padding_and_controls(self):
        chosen = joint.selection(self.data, 133)
        self.assertEqual(chosen, {"train": [1, 2], "noto-train": [0, 3]})
        for repeat in (False, True):
            for jitter in (False, True):
                with tempfile.TemporaryDirectory() as work:
                    a, b = joint.prepare(self.data, Path(work), chosen, repeat, jitter)
                    n = 264 if jitter else 256
                    u, v = (np.fromfile(p, np.uint8).reshape(4, n, n) for p in (a, b))
                    expected = [2, 3, 2, 3] if repeat else [2, 3, 5, 8]
                    offset = 4 if jitter else 0
                    np.testing.assert_array_equal(
                        u[:, 100 + offset, 175 + offset], expected
                    )
                    np.testing.assert_array_equal(u > 0, v > 0)
                    np.testing.assert_array_equal(v[v > 0], np.array(expected) + 20)
        chosen["train"].append(3)
        with (
            tempfile.TemporaryDirectory() as work,
            self.assertRaisesRegex(ValueError, "ink"),
        ):
            joint.prepare(self.data, Path(work), chosen, False, True)

    def test_duplicate_or_altered_training_rows_rejected(self):
        self.dataset(True)
        with self.assertRaisesRegex(ValueError, "distinct"):
            joint.selection(self.data, 1)
        self.dataset()
        (self.data / "train" / "input.raw").write_bytes(bytes(4 * 256 * 256))
        with self.assertRaisesRegex(ValueError, "Digest mismatch"):
            joint.selection(self.data, 1)

    def test_log_must_agree_with_experiment(self):
        row = {
            "epoch": 1,
            "wide": True,
            "pairs": 40,
            "batch": 16,
            "size": 264,
            "crop": 256,
            "quad": True,
            "detail": True,
            "balanced": False,
            "guide": None,
            "loss": 0.1,
        }
        joint.validate([row], 40, 1, True, True)
        for k, v in (
            ("size", 256),
            ("balanced", True),
            ("loss", np.nan),
            ("pairs", 39),
            ("epoch", 2),
            ("crop", None),
            ("wide", False),
        ):
            with self.assertRaisesRegex(ValueError, "training log"):
                joint.validate([{**row, k: v}], 40, 1, True, True)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            joint.validate([row], 40, 2, True, True)


if __name__ == "__main__":
    unittest.main()
