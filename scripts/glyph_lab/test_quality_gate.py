import tempfile
import unittest
from itertools import pairwise
from pathlib import Path

import numpy as np
from critical import estimate_risk, sensitive, windows
from disagreements import details, lost_components
from font_teacher import level
from gate import coverage, cutoffs, select_tiles
from metrics import save_json
from post import sample
from prepare import digest
from quality import SIZES
from repair import edits, shifted
from restore import restore
from weight import control, features, multiscale, starting_ink


class QualityGateTests(unittest.TestCase):
    def test_critical_pixels(self):
        patches = np.zeros((4, 9), np.uint8)
        patches[0, 3:6] = 255
        patches[1, 4] = 255
        patches[2, 4:6] = 255
        patches[3, :] = 255
        np.testing.assert_equal(sensitive(patches), [True, True, False, True])

    def test_edge_padding_is_background(self):
        image = np.ones((1, 4, 4), np.uint8) * 200
        index = (np.array([0]), np.array([0]), np.array([0]))
        np.testing.assert_equal(
            windows(image, index), [[0, 0, 0, 0, 200, 200, 0, 200, 200]]
        )

    def test_empty_candidate_uncertainty(self):
        ink = np.zeros((2, 256, 256), np.uint8)
        small = np.zeros((2, 24, 24), np.uint8)
        params = {
            "W0": np.zeros((40, 2)),
            "b0": 0.0,
            "W1": np.eye(2),
            "b1": 0.0,
            "W2": np.zeros((2, 1)),
            "b2": 0.0,
        }
        from critical import sample

        x, _, _, _ = sample(ink, [small, small], small)
        params["W0"] = np.zeros((x.shape[1], 2))
        hard, risk = estimate_risk(ink, [small, small], small, params)
        np.testing.assert_equal(hard, small)
        np.testing.assert_equal(risk, np.zeros((2, 2)))

    def test_risk_ties_not_separated(self):
        risk = np.repeat([0.0, 1.0], 50)
        labels = np.ones(100, bool)
        labels[50:53] = False
        bound = cutoffs(risk, labels)
        self.assertEqual(bound["0.99"], 0.0)
        report = coverage(risk, labels, bound)
        self.assertEqual(report["0.99"]["n"], 50)
        self.assertEqual(report["0.95"]["n"], 100)

    def test_one_outline_for_all_sizes(self):
        tiles = {
            s: [np.full((3, s, s), v, np.uint8) for v in [5, 100, 220]] for s in SIZES
        }
        output = select_tiles(tiles, np.array([0, 2, 1]))
        for s in SIZES:
            np.testing.assert_equal(output[s][:, 0, 0], [5, 220, 100])

    def test_weight_patches_center_on_same_subpixel(self):
        a = np.arange(256 * 256, dtype=np.uint8).reshape(256, 256)
        idx = (np.array([0, 34, 127]), np.array([0, 31, 127]))
        native = features(a, idx, 4).reshape(-1, 4, 4)
        for j, (y, x) in enumerate(zip(*idx, strict=True)):
            np.testing.assert_equal(
                native[j, 1:3, 1:3], a[2 * y : 2 * y + 2, 2 * x : 2 * x + 2]
            )
        np.testing.assert_equal(features(a[::2, ::2], idx, 3)[:, 4], a[::2, ::2][idx])
        with self.assertRaises(ValueError):
            features(a, idx, 3)

    def test_controls_monotonic(self):
        raw = np.zeros((1, 32, 32), np.uint8)
        raw[:, 6:26, 7:25] = 255
        scores = [int(control(raw, w).sum()) for w in [-2, -1.5, -0.5, 0, 0.5, 1, 2]]
        self.assertTrue(all(a < b for a, b in pairwise(scores)))

    def test_local_edit_preserves_unrelated_pixels(self):
        target = np.zeros((24, 24), np.uint8)
        tile = target.copy()
        target[10, 12] = 129
        anchors = edits(target, tile)
        self.assertEqual(anchors, [(24, 10, 12, 1)])
        high = np.full((48, 48), 120, np.uint8)
        result = shifted(high, anchors, 18)
        np.testing.assert_equal(result[20:22, 24:26], np.full((2, 2), 138, np.uint8))
        self.assertEqual(np.sum(result != high), 4)
        self.assertEqual(shifted(high, edits(tile, target), 150)[20, 24], 0)

    def test_missing_dot_size(self):
        y = np.zeros((24, 24), np.uint8)
        y[2, 4:7] = 255
        y[12, 12] = 128
        x = y.copy()
        x[12, 12] = 127
        finding = details(y, x, True)
        self.assertEqual(finding["crossings"], 1)
        self.assertFalse(finding["also_at_112_and_144"])
        self.assertEqual(finding["missing"][0]["area"], 1)
        self.assertEqual(lost_components(y, np.zeros_like(x))[0]["area"], 3)

    def test_multiscale_features_and_conditioning(self):
        pixels = np.zeros((256, 256), np.uint8)
        pixels[:2, :2] = [[150, 160], [170, 180]]
        idx = (np.array([0]), np.array([0]))
        patch = multiscale(pixels, idx, 4, 3)
        self.assertEqual(patch.shape, (1, 25))
        self.assertEqual(patch[0, 20], 165)
        np.testing.assert_equal(starting_ink(pixels, idx), [[150, 160, 170, 180]])
        self.assertEqual(
            [level(k) for k in (300, 400, 500, 550, 700)], [0, 64, 128, 159, 255]
        )
        with self.assertRaises(ValueError):
            level(850)

    def test_same_image_needs_no_residual(self):
        a = np.zeros((1, 256, 256), np.uint8)
        a[:, 12:132, 13:125] = 255
        x, y = sample(a, a, a, 4, 128, 5)
        self.assertEqual(x.shape, (128, (16 + 25) * 2))
        np.testing.assert_equal(y, np.zeros((128, 4)))

    def test_coverage_restorer_and_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "restore-editor128.npz"
            np.savez(
                path,
                W0=np.zeros((81, 4)),
                W1=np.eye(4),
                W2=np.eye(4),
                b0=0.0,
                b1=0.0,
                b2=0.0,
            )
            save_json(
                path.with_suffix(".json"),
                {
                    "mode": "editor128",
                    "sha256": digest(path),
                    "side": 128,
                    "width": 9,
                    "gain": 1.0,
                },
            )
            image = np.zeros((1, 128, 128), np.uint8)
            image[:, 33:60, 65:87] = 200
            got = restore(image, "editor128", Path(folder))
            np.testing.assert_equal(got, image.repeat(2, 1).repeat(2, 2))
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                restore(image, "editor128", Path(folder))


if __name__ == "__main__":
    unittest.main()
