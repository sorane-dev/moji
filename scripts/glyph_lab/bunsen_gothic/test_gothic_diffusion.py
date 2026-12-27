"""Check teacher isolation, seed handling and guide provenance without a GPU."""

from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

if __package__:
    from . import gothic_bench as bench
    from . import gothic_diffusion as diffusion
    from .gothic_data import digest
else:
    import gothic_bench as bench
    import gothic_diffusion as diffusion
    from gothic_data import digest


class DenoisingTests(unittest.TestCase):
    def test_training_guide_rejects_changed_inputs_and_truncation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw = root / "coarse.raw"
            raw.write_bytes(bytes(65536))
            info = {"count": 1, "split": "train", "model": "test"}
            (root / "coarse.json").write_text(
                json.dumps({**info, "guide": digest(raw)})
            )
            self.assertEqual(diffusion.check_guide(root, info)["count"], 1)
            with self.assertRaises(ValueError):
                diffusion.check_guide(root, {**info, "model": "other"})
            raw.write_bytes(bytes(65535))
            with self.assertRaises(ValueError):
                diffusion.check_guide(root, info)

    def test_sampling_only_receives_source_and_guide(self):
        x = np.zeros((3, 256, 256), np.uint8)
        g = np.full_like(x, 150)

        def inference(cmd, *, check):
            self.assertTrue(check)
            self.assertNotIn("--target", cmd)

            def option(name):
                return cmd[cmd.index(name) + 1]

            self.assertEqual(option("--steps"), "4")
            self.assertEqual(option("--seed"), "17")
            self.assertEqual(x.tobytes(), Path(option("--input")).read_bytes())
            self.assertEqual(g.tobytes(), Path(option("--guide")).read_bytes())
            np.full_like(g, 230).tofile(option("--out"))

        sampler = diffusion.Sampler(
            Path("model.bpk"), "diffusion", False, seed=17, strength=0.25
        )
        with (
            patch.object(bench, "run_glyph_transfer", return_value=g),
            patch.object(diffusion.subprocess, "run", side_effect=inference),
        ):
            y = bench.predict([Path("base.bpk")], x, denoise=sampler)
            np.testing.assert_array_equal(y, np.full_like(x, 170))
            with self.assertRaises(ValueError):
                bench.predict([Path("base.bpk")], x, denoise=sampler, wide=True)
            with self.assertRaisesRegex(ValueError, "Unpaired"):
                sampler(x[:1], g, "flex")

    def test_only_valid_denoising_schedules_and_strengths(self):
        for kwargs in (
            {"steps": 3},
            {"temperature": 1.01},
            {"strength": 0},
            {"seed": -1},
        ):
            with self.assertRaisesRegex(ValueError, "sampler"):
                diffusion.Sampler(Path("x"), "diffusion", False, **kwargs)
        with self.assertRaises(ValueError):
            diffusion.Sampler(Path("x"), "direct", False)
        p = argparse.ArgumentParser()
        diffusion.sampling_options(p)
        self.assertIsNone(diffusion.sampler(p.parse_args([])))
        with self.assertRaisesRegex(ValueError, "require"):
            diffusion.sampler(p.parse_args(["--steps", "2"]))

    def test_bind_checkpoint_to_guide_and_partition(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            coarse, checkpoint, manifest = (
                root / p for p in ("base.bpk", "epoch-001.bpk", "manifest.json")
            )
            for p in (coarse, checkpoint, manifest):
                p.write_bytes(p.name.encode())
            (root / "inputs.json").write_text(
                json.dumps(
                    {
                        "model": digest(coarse),
                        "data": digest(manifest),
                        "split": "train",
                    }
                )
            )
            (root / "checkpoints.json").write_text(
                json.dumps({"1": digest(checkpoint)})
            )
            (root / "training.json").write_text(
                json.dumps([{"epoch": 1, "method": "direct", "wide": False}])
            )
            args = argparse.Namespace(
                denoise=checkpoint,
                model=[coarse],
                data=root,
                wide=False,
                blend_wide=None,
                denoise_binary=Path("run"),
                temperature=None,
                steps=None,
                strength=None,
                sample_seed=None,
            )
            control = diffusion.sampler(args)
            self.assertEqual(
                (control.method, control.steps, control.temperature), ("direct", 1, 0)
            )
            for p in (coarse, checkpoint, manifest):
                content = p.read_bytes()
                p.write_bytes(b"oops")
                with self.assertRaisesRegex(ValueError, "Incompatible"):
                    diffusion.sampler(args)
                p.write_bytes(content)

    def test_training_trajectory_needs_a_valid_schedule(self):
        self.assertEqual(diffusion.trajectory(None, None, "direct"), {})
        self.assertEqual(
            diffusion.trajectory(4, None, "diffusion"),
            {"trajectory": 4, "train_temperature": 1.0},
        )
        for n, t, m in [
            (None, 0.0, "diffusion"),
            (3, 1.0, "diffusion"),
            (True, 1.0, "diffusion"),
            (4, float("nan"), "diffusion"),
            (4, 1.01, "diffusion"),
            (1, 0.0, "direct"),
        ]:
            with self.subTest(schedule=(n, t, m)), self.assertRaises(ValueError):
                diffusion.trajectory(n, t, m)

    def test_full_path_defaults_and_explicit_ablation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            model = root / "initial.bpk"
            checkpoint = root / "epoch-001.bpk"
            manifest = root / "manifest.json"
            for p in (model, checkpoint, manifest):
                p.write_bytes(p.name.encode())
            info = {
                "model": digest(model),
                "data": digest(manifest),
                "split": "train",
                "trajectory": 2,
                "train_temperature": 0.0,
            }
            row = {
                "epoch": 1,
                "method": "diffusion",
                "wide": False,
                "trajectory": 2,
                "train_temperature": 0.0,
            }
            (root / "inputs.json").write_text(json.dumps(info))
            (root / "training.json").write_text(json.dumps([row]))
            (root / "checkpoints.json").write_text(
                json.dumps({"1": digest(checkpoint)})
            )
            args = argparse.Namespace(
                denoise=checkpoint,
                model=[model],
                data=root,
                wide=False,
                blend_wide=None,
                denoise_binary=Path("binary"),
                temperature=None,
                steps=None,
                strength=None,
                sample_seed=None,
            )
            trained = diffusion.sampler(args)
            self.assertEqual((trained.steps, trained.temperature), (2, 0.0))
            args.steps = 4
            args.temperature = 0.75
            control = diffusion.sampler(args)
            self.assertEqual((control.steps, control.temperature), (4, 0.75))
            (root / "inputs.json").write_text(json.dumps({**info, "trajectory": 4}))
            with self.assertRaisesRegex(ValueError, "trajectory"):
                diffusion.sampler(args)

    def test_style_report_keeps_the_whole_denominator(self):
        row = {
            "raw": 0.7,
            "mass": 1.0,
            "far": 0,
            "status": "standard",
            "stroke": 0,
            "counter": 0,
            "lost": False,
            "merged": 0,
            "style": [0.5, 2, 3, 0.1, 12.0, 0.02],
            "teacher_style": [0.55, 3, 3, 0.2, 13.0, 0.01],
            **{f"iou{n}": 0.8 for n in bench.SIZES},
        }
        result = bench.summarize([row])
        self.assertEqual(result["style"]["straight"]["error"], 0.05)
        self.assertEqual(result["style"]["axis_corners"]["error"], 1.0)
        self.assertIsNone(bench.summarize([row, {**row, "style": None}])["style"])
        with self.assertRaises(ValueError):
            bench.summarize([row, {**row, "style": [0.1]}])
