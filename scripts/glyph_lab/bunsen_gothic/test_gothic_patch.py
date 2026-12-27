"""Only checked training rows and single-input generators reach the patch learner."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import gothic_patch as learner
    from .gothic_data import digest, save
else:
    import gothic_patch as learner
    from gothic_data import digest, save


class PatchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = self.root / "data"
        self.data.mkdir()
        sets = {}
        for part in ("train", "noto-train"):
            d = self.data / part
            d.mkdir()
            rows = [{"radical": 2}]
            save(d / "rows.json", rows)
            for name in ("input", "mj", "target"):
                (d / f"{name}.raw").write_bytes(bytes(65536))
            sets[part] = {"count": 1, "files": {p.name: digest(p) for p in d.iterdir()}}
        save(self.data / "manifest.json", {"size": 256, "sets": sets})
        self.model = self.root / "epoch-001.bpk"
        self.model.write_bytes(b"quad")
        self.config = {
            "epoch": 1,
            "detail": True,
            "quad": True,
            "size": 256,
            "guide": None,
            "wide": True,
        }
        save(self.root / "training.json", [self.config])
        save(self.root / "checkpoints.json", {"1": digest(self.model)})
        save(self.root / "inputs.json", {"data": digest(self.data / "manifest.json")})
        self.bin = self.root / "patch"
        self.bin.write_bytes(b"test")

    def test_architecture_and_hashes(self):
        self.assertTrue(learner.starting_point(self.data, self.model))
        with self.assertRaisesRegex(ValueError, "generator"):
            learner.starting_point(self.data, self.root / "judge-001.bpk")
        for key, value in (
            ("detail", False),
            ("quad", False),
            ("guide", "second"),
            ("size", 512),
        ):
            save(self.root / "training.json", [{**self.config, key: value}])
            with self.assertRaisesRegex(ValueError, "single-input"):
                learner.starting_point(self.data, self.model)
        save(self.root / "training.json", [self.config])
        self.model.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Unrelated"):
            learner.starting_point(self.data, self.model)

    def args(self, weight, noto=False):
        return SimpleNamespace(
            binary=self.bin,
            data=self.data,
            out=self.root / f"run-{weight}",
            initial=self.model,
            device="flex",
            epochs=1,
            lr=1e-4,
            judge_lr=4e-4,
            seed=133,
            noto=noto,
            weight=weight,
        )

    def test_critic_is_optional_and_stored_separately(self):
        def simulate(cmd, *, check):
            self.assertTrue(check)
            self.assertIn("--wide", cmd)
            value = float(cmd[cmd.index("--weight") + 1])
            split = "train" if value else "noto-train"
            self.assertEqual(
                cmd[cmd.index("--target") + 1], str(self.data / split / "target.raw")
            )
            out = Path(cmd[cmd.index("--out") + 1])
            save(
                out / "training.json",
                [
                    {
                        "pairs": 1,
                        "epoch": 1,
                        "wide": True,
                        "weight": value,
                        "content": 0.12,
                        "critic": value * 9,
                        "style": value * 10,
                    }
                ],
            )
            (out / "epoch-001.bpk").write_bytes(b"generator")
            if value:
                (out / "judge-001.bpk").write_bytes(b"judge")

        with patch.object(learner.subprocess, "run", side_effect=simulate):
            for w in (0, 0.025):
                args = self.args(w, not w)
                learner.train(args)
                records = json.loads((args.out / "checkpoints.json").read_text())
                self.assertEqual(records, {"1": digest(args.out / "epoch-001.bpk")})
                self.assertEqual((args.out / "judges.json").exists(), bool(w))

    def test_reject_changed_training_or_failed_control(self):
        a = self.args(0)

        def invalid(cmd, *, check):
            save(
                a.out / "training.json",
                [
                    {
                        "pairs": 1,
                        "epoch": 1,
                        "wide": True,
                        "weight": 0,
                        "content": 0.1,
                        "critic": 0.01,
                        "style": 0,
                    }
                ],
            )

        with (
            patch.object(learner.subprocess, "run", side_effect=invalid),
            self.assertRaisesRegex(ValueError, "training log"),
        ):
            learner.train(a)
        self.assertFalse((a.out / "checkpoints.json").exists())
        (self.data / "train/input.raw").write_bytes(bytes(32))
        with (
            patch.object(learner.subprocess, "run") as process,
            self.assertRaisesRegex(ValueError, "size"),
        ):
            learner.train(self.args(0.025))
        process.assert_not_called()
