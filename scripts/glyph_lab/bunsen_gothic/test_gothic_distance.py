"""Calibration of the signed distance targets and paired data guards."""

import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

if __package__:
    from . import gothic_diffusion as diffusion
    from . import gothic_distance as sdf
    from .gothic_data import digest
else:
    import gothic_diffusion as diffusion
    import gothic_distance as sdf
    from gothic_data import digest


class FieldTests(unittest.TestCase):
    def test_signed_zero_respects_coverage_and_origin(self):
        ramp = np.array([[0] * 10 + [51, 127, 128, 205] + [255] * 10], np.uint8)
        raw = sdf.field(ramp)
        self.assertTrue(np.all(np.diff(raw.astype(int)) >= 0))
        self.assertEqual(raw[0, 0], 0)
        self.assertEqual(raw[0, -1], 255)
        for width in (1, 3, 12):
            decoded = sdf.coverage(raw, width)
            np.testing.assert_array_equal(decoded >= 128, ramp >= 128)
        np.testing.assert_array_equal(sdf.field(255 - ramp), 255 - raw)

    def test_signed_band_preserves_a_single_pixel_hole(self):
        mask = np.full((32, 32), 255, np.uint8)
        mask[17, 11] = 0
        field = sdf.field(mask)
        self.assertLess(field[17, 11], 128)
        self.assertGreater(field[17, 10], 128)
        self.assertGreater(field[17, 9], field[17, 10])
        # A half-code rounding error expands by 2 * RADIUS at one pixel.
        np.testing.assert_allclose(
            sdf.coverage(field, 1), mask, atol=sdf.RADIUS, rtol=0
        )
        np.testing.assert_array_equal(sdf.coverage(field, 1) >= 128, mask >= 128)
        np.testing.assert_array_equal(sdf.field(mask.T), field.T)

    def test_blank_and_full(self):
        for v in (0, 255):
            tile = np.full((8, 12), v, np.uint8)
            np.testing.assert_array_equal(sdf.field(tile), tile)
        with self.assertRaises(ValueError):
            sdf.field(tile.astype(float))
        with self.assertRaises(ValueError):
            sdf.coverage(tile, 0)
        with self.assertRaises(ValueError):
            sdf.coverage(tile, np.nan)

    def test_refuse_unequal_pair_before_invoking_predictor(self):
        x = np.zeros((1, 256, 256), np.uint8)
        model = sdf.Corrector(Path("example"), "distance", False)
        with self.assertRaises(ValueError):
            model(x, x[:0], "flex")
        with self.assertRaises(ValueError):
            sdf.Corrector(Path("example"), "binary", False)
        with self.assertRaises(ValueError):
            sdf.Corrector(Path("example"), "distance", False, strength=1.2)


class DistanceSamplerTests(unittest.TestCase):
    def test_distance_schedule_and_checkpoint_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            guide, model, manifest = [
                root / name for name in ("guide.bpk", "epoch-001.bpk", "manifest.json")
            ]
            for p in (guide, model, manifest):
                p.write_bytes(p.name.encode())
            meta = {
                "model": digest(guide),
                "data": digest(manifest),
                "split": "train",
                "wide": False,
                "representation": "distance",
                "radius": sdf.RADIUS,
            }
            (root / "inputs.json").write_text(json.dumps(meta))
            (root / "checkpoints.json").write_text(json.dumps({"1": digest(model)}))
            parser = argparse.ArgumentParser()
            diffusion.sampling_options(parser)
            args = parser.parse_args(["--denoise", str(model), "--field-width", "2.5"])
            args.transfer = Path("run")
            args.wide = False
            args.model = [guide]
            args.blend_wide = None
            args.data = root
            self.assertEqual(diffusion.sampler(args).width, 2.5)
            args.temperature = 0.0
            with self.assertRaises(ValueError):
                diffusion.sampler(args)
            args.temperature = None
            meta["representation"] = "coverage"
            (root / "inputs.json").write_text(json.dumps(meta))
            with self.assertRaises(ValueError):
                diffusion.sampler(args)
            args.field_width = None
            self.assertEqual(diffusion.sampler(args).representation, "coverage")
            model.write_bytes(b"other")
            with self.assertRaises(ValueError):
                diffusion.sampler(args)

    def test_control_receives_the_same_two_inputs_with_no_target(self):
        x = np.zeros((2, 256, 256), np.uint8)
        guess = np.full_like(x, 40)
        model = sdf.Corrector(Path("model.bpk"), "coverage", False, strength=0.5)

        def infer(cmd, check):
            self.assertTrue(check)
            self.assertNotIn("--target", cmd)

            def arg(flag):
                return Path(cmd[cmd.index(flag) + 1])

            self.assertEqual(arg("--input").read_bytes(), guess.tobytes())
            self.assertEqual(arg("--guide").read_bytes(), x.tobytes())
            np.full_like(x, 130).tofile(arg("--out"))

        with patch.object(sdf.subprocess, "run", side_effect=infer):
            np.testing.assert_array_equal(model(x, guess, "flex"), np.full_like(x, 85))
