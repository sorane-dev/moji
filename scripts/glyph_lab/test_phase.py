import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch
from bundle import load
from critical import estimate_risk
from finish import Finisher, infer, snapshot
from finish import patches as training_patches
from metrics import save_json
from phase import Coverage, patches, predict, record
from phase import load as load_phase
from prepare import digest
from proof import proof_rows
from repair import offset_edges
from weight import field_condition, interpolate_field
from weight_study import match_ink


class PhaseTest(unittest.TestCase):
    def test_denominator_three(self):
        raw = np.full((1, 256, 256), 128, np.uint8)
        for size, width in ((24, 16), (48, 12)):
            (tile, phases, base), _, _ = patches(raw, size, 8)
            self.assertEqual(tile.shape, (size**2, width, width))
            np.testing.assert_array_equal(np.bincount(phases), np.full(9, size**2 // 9))
            np.testing.assert_equal(base, 128)
            # The border of the em cannot wrap onto the opposite side.
            self.assertEqual(tile[0, 0, 0], 0)
            self.assertEqual(tile[0, -1, -1], 128)

    def test_checkpointed_phase_inference(self):
        with tempfile.TemporaryDirectory() as path:
            file = Path(path) / "coverage.npz"
            model = Coverage(24, width=4)
            for param in model.parameters():
                param.data.zero_()
            model.head.bias.data.fill_(0.5)
            record(file, model)
            save_json(
                file.with_suffix(".json"),
                {"model": digest(file), "size": 24, "width": 4, "depth": 2},
            )
            raw = np.full((2, 256, 256), 126, np.uint8)
            raw[1] = 0
            mask = predict(load_phase(file, 24), raw, 24)
            np.testing.assert_equal(mask[0], 128)
            np.testing.assert_equal(mask[1], 0)
            with self.assertRaises(ValueError):
                load_phase(file, 48)
            file.write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                load_phase(file, 24)

    def test_correct_phase_probability_polarity(self):
        raw = np.zeros((1, 256, 256), np.uint8)
        coarse = np.zeros((1, 24, 24), np.uint8)
        dark = coarse.copy()
        dark[:, 2, 2] = 129
        signal = coarse.astype(np.float32)
        signal[:, 2, 2] = 127.6
        result, risk = estimate_risk(raw, [coarse, dark], coarse, None, signal)
        self.assertEqual(result[0, 2, 2], 255)
        self.assertLess(risk[1, 0], risk[0, 0])

    def test_contour_offset_is_local(self):
        mask = np.zeros((16, 16), np.uint8)
        mask[:, :8] = 255
        bigger = offset_edges(mask, [(2, 0, 1, 1)], 1)
        np.testing.assert_equal(bigger[8:], mask[8:])
        np.testing.assert_equal(bigger[:8, 8], 255)
        smaller = offset_edges(mask, [(2, 1, 0, -1)], 1)
        np.testing.assert_equal(smaller[:8], mask[:8])
        np.testing.assert_equal(smaller[8:, 7], 0)

    def test_condition_has_fixed_endpoints(self):
        self.assertEqual(field_condition(300), (300, 1))
        self.assertEqual(field_condition(400), (700, 0))
        self.assertEqual(field_condition(500), (700, 1 / 3))
        self.assertEqual(field_condition(700), (700, 1))
        with self.assertRaises(ValueError):
            field_condition(701)
        img = np.arange(256, dtype=np.uint8).reshape(16, 16)
        np.testing.assert_equal(interpolate_field(img, np.ones_like(img), 0.0), img)
        with self.assertRaises(ValueError):
            interpolate_field(img, img, 1.1)
        self.assertEqual(match_ink(lambda x: x * 0.25, 136.5, 500), 546)
        self.assertEqual(match_ink(lambda x: 1.0, 2.0, 500), 500)

    def test_refiner_uses_aligned_patches(self):
        arr = np.zeros((1, 128, 128), np.uint8)
        arr[:, 7, 8] = 255
        high = arr.repeat(2, 1).repeat(2, 2)
        x, y = training_patches([arr, arr, high], [0], [7], [8], 16)
        self.assertEqual(tuple(x.shape), (1, 2, 16, 16))
        self.assertEqual(y.sum().item(), 4.0)
        torch.testing.assert_close(y[:, :, ::2, ::2], x[:, 1:2])
        with tempfile.TemporaryDirectory() as path:
            file = Path(path) / "test.npz"
            net = Finisher()
            for param in net.parameters():
                param.data.zero_()
            snapshot(file, net, {})
            spec = {"path": str(file), "sha256": digest(file)}
            generated = infer(spec, arr, arr)
            self.assertEqual(generated.shape, high.shape)
            self.assertGreater(generated[0, 14, 16], generated[0, 12, 16])
            with self.assertRaisesRegex(ValueError, "changed"):
                infer({**spec, "sha256": "0" * 64}, arr, arr)


class ExportTest(unittest.TestCase):
    def test_proof_mapping_consistency(self):
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path)
            file = folder / "mapping.csv"
            header = "id,local_pua,cursive_candidate,structure_match_all,changed_sizes,missing_sizes,risk,local_edit\n"
            file.write_text(header + "GJ000001,U+F0000,0,0,24 48,24,0.2,1\n")
            row = next(proof_rows(folder, 0.15))
            self.assertEqual(row["cp"], 0xF0000)
            self.assertFalse(row["low"])
            self.assertEqual(row["changed"], [24, 48])
            file.write_text(header + "GJ000001,U+F0001,0,1,,,0.1,0\n")
            with self.assertRaises(ValueError):
                list(proof_rows(folder, 0.2))

    def test_bundle_cannot_reference_another_model(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            plan = root / "plan.json"
            file = root / "model.npz"
            file.write_bytes(b"example")
            for key in ("@bundle/model.npz", "@bundle/../other.npz", "/tmp/out"):
                save_json(plan, {"spec": {"path": key}})
                save_json(
                    root / "bundle.json",
                    {"files": {"plan.json": digest(plan), "model.npz": digest(file)}},
                )
                if key == "@bundle/model.npz":
                    self.assertEqual(
                        load(root, plan)["spec"]["path"], str(file.resolve())
                    )
                else:
                    with self.assertRaises(ValueError):
                        load(root, plan)
            file.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "changed"):
                load(root, plan)
