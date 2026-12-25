"""Tests for the second-stage experiments. No font corpora are needed."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from comparison import interval, paired
from detail_eval import as128, double, from_masks, measure, phase_average
from emphasis import fragile
from highres import images
from outline import roundtrip
from PIL import Image
from post import edge_indices, features
from prepare import digest
from quality import SIZES, compare, metrics
from raster_proxy import area
from specimen import read_png
from subpixel import cells, predict


class RegionTest(unittest.TestCase):
    def test_count_neutral_lost_dot(self):
        a = np.zeros((24, 24), np.uint8)
        a[5:12, 5:12] = 255
        a[20, 20] = 255
        b = a.copy()
        b[20, 20] = 0
        b[20, 2] = 255
        m = metrics(a, b)
        self.assertEqual((m["topology"], m["lost"], m["changed"]), (0, 1, 1))

    def test_relocated_hole(self):
        a = np.full((24, 24), 255, np.uint8)
        a[5:8, 5:8] = 0
        b = a[::-1].copy()
        m = metrics(a, b)
        self.assertEqual((m["topology"], m["lost"], m["changed"]), (0, 0, 1))

    def test_connected_and_complementary_rules(self):
        a = np.eye(8, dtype=np.uint8) * 255
        b = a.copy()
        b[4, 4] = 127
        self.assertEqual(metrics(a, b)["components_delta"], 1)
        b[4, 4] = 128
        self.assertEqual(metrics(a, b)["changed"], 0)
        self.assertEqual(metrics(a, a)["iou"], 1.0)

    def test_one_based_overflow(self):
        a = np.stack([np.eye(24, dtype=np.uint8) * 255] * 2)
        d = compare({24: a}, {24: a}, {24: [2]}, ["a", "b"])
        self.assertEqual([r["pass"] for r in d["rows"]], [True, False])

    def test_cluster_and_paired(self):
        a = np.stack([np.eye(24, dtype=np.uint8) * 255] * 2)
        refs = {k: a for k in SIZES}
        over = {k: [] for k in SIZES}
        old = compare(refs, refs, {**over, 24: [1]}, ["a", "b"])["rows"]
        new = compare(refs, refs, {**over, 128: [2]}, ["a", "b"])["rows"]
        records = [{"id": "a", "radical": 1}, {"id": "b", "radical": 2}]
        report = paired(records, old, new)
        self.assertEqual(
            report["strict"], {"before": 1, "after": 1, "regressed": 1, "gained": 1}
        )
        with self.assertRaises(ValueError):
            paired(records, old[::-1], new)
        self.assertEqual(
            interval(records, {"constant": np.ones(2)})["effects"]["constant"]["ci95"],
            [1, 1],
        )

    def test_symmetrical_emphasis(self):
        ink = np.zeros((1, 19, 19), np.uint8)
        ink[0, 6:13, 3:16] = 255
        ink[0, 5:14, 8] = 0
        self.assertTrue(np.array_equal(fragile(ink, 5), fragile(255 - ink, 5)))
        self.assertEqual(fragile(ink, 5)[0, 8, 8], 255)
        self.assertEqual(fragile(ink, 5)[0, 0, 0], 0)


class RasterTest(unittest.TestCase):
    def test_subpixels_are_aligned(self):
        a = np.arange(64, dtype=np.uint8).reshape(8, 8)
        z = cells(a, 4)
        np.testing.assert_equal(z[1, 3], a[2:4, 6:8])
        z[1, 3] = 2
        np.testing.assert_equal(a[2:4, 6:8], 2)

    def test_roundtrip_rotations(self):
        # Simulate a model that faithfully repeats the centre of every patch.
        first = np.zeros((9, 2), np.float32)
        first[4] = [1, -1]
        params = {
            "W0": first,
            "W1": np.eye(2, dtype=np.float32),
            "W2": np.tile([[1.0], [-1.0]], (1, 4)).astype(np.float32),
            "b0": 0.0,
            "b1": 0.0,
            "b2": 0.0,
        }
        image = np.arange(256, dtype=np.uint8).reshape(16, 16)
        for steps in (1, 4, 8):
            np.testing.assert_equal(
                predict(image, params, steps), np.repeat(np.repeat(image, 2, 0), 2, 1)
            )

    def test_non_integer_reduction(self):
        mask = np.zeros((1, 256, 256), np.uint8)
        mask[:, :, :128] = 255
        for s in SIZES:
            projected = area(mask, s)
            np.testing.assert_equal(projected[:, :, : s // 2], 255)
            np.testing.assert_equal(projected[:, :, s // 2 :], 0)
        np.testing.assert_equal(as128(mask), area(mask, 128))
        np.testing.assert_equal(double(mask[:, :128, :128]), 255)

    def test_shift_restores_all_borders(self):
        x = np.arange(1024, dtype=np.uint8).reshape(1, 32, 32)
        with patch("detail_eval.infer", side_effect=lambda _s, x, _g: x):
            for phases in [1, 4, 16]:
                np.testing.assert_equal(phase_average({"phases": phases}, x), x)

    def test_one_source_at_two_resolutions(self):
        x = np.arange(256 * 256, dtype=np.uint8).reshape(1, 256, 256)
        spec = {"guide": True, "side": 256, "coarse": {"side": 128, "guide": False}}
        with patch(
            "detail_eval.infer", side_effect=lambda _s, x, g: x if g is None else g
        ):
            np.testing.assert_equal(from_masks(spec, x), x)
            small = {"side": 128, "guide": False}
            ensemble = {"members": [(1, spec), (1, small)], "side": 256}
            expected = np.rint((x.astype(float) + double(as128(x))) / 2)
            np.testing.assert_equal(from_masks(ensemble, x), expected)

    def test_post_identifies_the_edge(self):
        x = np.zeros((32, 32), np.uint8)
        x[8:28, 8:28] = 255
        indices = edge_indices(x)
        f = features(x, 255 - x, indices, 5)
        self.assertEqual(f.shape[1], 50)
        np.testing.assert_equal(f[:, 12], x[indices])
        np.testing.assert_equal(f[:, 37], 255 - x[indices])

    def test_local_font_roundtrip(self):
        x = np.zeros((1, 128, 128), np.uint8)
        x[:, 10:117, 16:111] = 255
        x[:, 20:107, 26:100] = 0
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "test.otf"
            masks, nbytes, over = roundtrip(
                x,
                SIZES,
                workers=1,
                fractional=True,
                font_args=["--no-simplify", "--upem", "2048"],
                font_output=out,
            )
            self.assertEqual(nbytes, out.stat().st_size)
            self.assertTrue(all(not group for group in over.values()))
            self.assertEqual(metrics(x[0], masks[128][0])["changed"], 0)
            ttf, _, _ = roundtrip(
                x,
                [128],
                workers=1,
                fractional=True,
                font_args=["--ttf", "--upem", "2048"],
            )
            self.assertEqual(metrics(x[0], ttf[128][0])["topology"], 0)


class IsolationTest(unittest.TestCase):
    def test_no_tuning_of_a_final_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            for part in ["gj", "test"]:
                with self.assertRaisesRegex(ValueError, "reserve all tuning"):
                    measure(Path(tmp), part, "test", {}, None, "study")

    def test_changed_mask_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            f = folder / "src128.raw"
            f.write_bytes(bytes(128 * 128))
            (folder / "manifest.json").write_text(
                json.dumps({"rows": [{}], "masks": {f.name: digest(f)}})
            )
            self.assertEqual(images(folder, "src", 128).shape, (1, 128, 128))
            f.write_bytes(bytes(128 * 128 - 1))
            with self.assertRaises(ValueError):
                images(folder, "src", 128)

    def test_alpha_on_white_and_wrong_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.png"
            image = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
            image.putpixel((10, 15), (0, 0, 0, 255))
            image.save(path)
            x = read_png(path, 128)
            self.assertEqual(x[15, 10], 255)
            self.assertEqual(int(x.sum()), 255)
            with self.assertRaises(ValueError):
                read_png(path, 256)


if __name__ == "__main__":
    unittest.main()
