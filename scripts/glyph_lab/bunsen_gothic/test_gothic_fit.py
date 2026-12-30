"""Round-trip the curves and verify cache rejection, with no model or source fonts."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from fontTools.pens.ttGlyphPen import TTGlyphPen

if __package__:
    from . import gothic_fit as fitter
    from .gothic_cache import Chunk, fingerprint
    from .gothic_geometry import Outline
    from .gothic_quality import render, soft_iou, structure_error
else:
    import gothic_fit as fitter
    from gothic_cache import Chunk, fingerprint
    from gothic_geometry import Outline
    from gothic_quality import render, soft_iou, structure_error


def sample():
    x = np.zeros((256, 256), np.uint8)
    x[30:218, 28:210] = 255
    x[50:190, 50:186] = 0
    x[45:125, 220:232] = 255
    return x


class FitterTests(unittest.TestCase):
    def test_large_ring_failure_never_leaves_the_hole_behind(self):
        a = sample()
        original = fitter.ring

        def fail_outer(poly, *args):
            if cv2.contourArea(poly) > 200000:
                raise ValueError("retraced or degenerate ring")
            return original(poly, *args)

        with patch.object(fitter, "ring", side_effect=fail_outer):
            result = fitter.fit(a, a)
            self.assertIsNone(result.glyph)
            self.assertGreater(result.failures["ring"], 0)
            self.assertEqual(result.rings[0]["kind"], "outer")
            self.assertGreater(result.rings[0]["area"], 20000)
            self.assertIsNone(fitter.resolve(a, a).glyph)

    def test_retry_must_preserve_source_and_original_prediction(self):
        a = sample()
        before = fitter.ring

        def fail_first(poly, *args):
            if not getattr(fail_first, "called", False):
                fail_first.called = True
                raise ValueError("test")
            return before(poly, *args)

        with patch.object(fitter, "ring", side_effect=fail_first):
            trial = fitter.fit(a, a)
        self.assertIsNotNone(trial.glyph)
        self.assertEqual(trial.trials, 2)
        actual = render(fitter.compile_face([trial.glyph]), 1)
        self.assertIsNone(structure_error(a, actual))
        self.assertGreater(soft_iou(a, actual), 0.90)
        self.assertEqual(Outline(trial.glyph).hits(), 0)
        missing = a.copy()
        missing[:, 215:] = 0
        self.assertIsNone(fitter.fit(a, missing).glyph)

    def test_local_guide_reopens_a_counter_and_leaves_distant_ink_unchanged(self):
        original = sample()
        original[35:44, 90:116] = 0
        before = sample()
        self.assertEqual(structure_error(original, before), "counter_lost")
        trial = fitter.resolve(original, before, cut=120.0)
        self.assertIsNotNone(trial.glyph)
        self.assertEqual(trial.params["image"], "guided")
        self.assertGreaterEqual(trial.params["before_iou"], 0.93)
        actual = render(fitter.compile_face([trial.glyph]), 1)
        self.assertIsNone(structure_error(original, actual))
        self.assertIsNone(
            fitter.resolve(original, before, cut=120.0, guidance=False).glyph
        )
        a = fitter.guide(original, before, 120.0, 0.9)
        np.testing.assert_array_equal(before[100:], a[100:])

    def test_stabilize_recovers_local_ink_without_copying_the_source(self):
        prediction = np.zeros((256, 256), np.uint8)
        prediction[65:100, 22:88] = 240
        source = prediction.copy()
        source[178:190, 190:202] = 255
        source[20:23, 201:204] = 255
        result = fitter.stabilize(source, prediction)
        self.assertGreater(result[184, 196], 128)
        self.assertLess(result[21, 202], 128)
        np.testing.assert_array_equal(
            result[40:120, :136], fitter.stabilize(prediction, prediction)[40:120, :136]
        )
        self.assertEqual(result.dtype, np.uint8)

    def test_padded_results_use_the_original_em(self):
        a = sample()
        small = cv2.resize(np.pad(a, 32), (256, 256), interpolation=cv2.INTER_AREA)
        r = fitter.resolve(a, small, padded=True)
        self.assertIsNotNone(r.glyph)
        actual = render(fitter.compile_face([r.glyph]), 1)
        self.assertGreater(soft_iou(actual, a), 0.90)

    def test_quadratic_checker_rejects_touching_shapes(self):
        pen = TTGlyphPen(None)
        for dx in (0, 80):
            pen.moveTo((dx, 0))
            pen.lineTo((dx + 100, 10))
            pen.lineTo((dx + 100, 100))
            pen.lineTo((dx, 120))
            pen.closePath()
        g = pen.glyph()
        self.assertGreater(Outline(g).hits(), 0)
        g.endPtsOfContours[-1] += 10
        with self.assertRaises(ValueError):
            Outline(g)

    def test_quadratic_collapsed_by_scaling_has_zero_area(self):
        # U+1B085 in the scaled Sans master. With FMA, cubic conversion used
        # to assign area to the straight return path and keep an extra ring.
        for dx, dy in ((0, 0), (-1552, -2), (110, 99)):
            ring = SimpleNamespace(
                coordinates=[(x + dx, 405 + dy) for x in (1567, 1574, 1578)],
                flags=bytearray([1, 0, 1]),
                endPtsOfContours=[2],
            )
            self.assertEqual(Outline(ring).hits(), -1)
            ring.coordinates[1] = (1574 + dx, 406 + dy)
            self.assertEqual(Outline(ring).hits(), 0)

    def test_vertical_origin_survives_bounding_box_change(self):
        tt = {
            "glyf": {"A": SimpleNamespace(yMax=1760)},
            "hmtx": {"A": (2000, 21)},
            "vmtx": {"A": (2048, 42)},
        }
        new = SimpleNamespace(yMax=1700, xMin=-15)
        fitter.set_metrics(tt, "A", new, tt)
        self.assertEqual(tt["vmtx"]["A"], (2048, 102))
        self.assertEqual(tt["hmtx"]["A"], (2000, -15))


class CacheTests(unittest.TestCase):
    def test_model_order_shape_and_truncated_files(self):
        with TemporaryDirectory() as folder:
            file = Path(folder) / "x.npz"
            src = Path(folder) / "model"
            src.write_bytes(b"first")
            key = fingerprint(src, src, src, size=256)
            src.write_bytes(b"other")
            alt = fingerprint(src, src, src, size=256)
            self.assertNotEqual(key, alt)
            a = Chunk(file, key, (1, 2))
            m = np.stack([sample(), sample()])
            a.write(src=m, pred=m)
            self.assertTrue(a.ready())
            for other in (
                Chunk(file, alt, a.gids),
                Chunk(file, key, (2, 1)),
                Chunk(file, key, (1,)),
            ):
                self.assertFalse(other.ready())
                with self.assertRaisesRegex(ValueError, "rerun infer"):
                    other.read()
            with self.assertRaises(ValueError):
                a.write(src=m, pred=m[:1])
            self.assertTrue(a.ready())
            file.write_bytes(file.read_bytes()[:40])
            self.assertFalse(a.ready())

    def test_motion_requires_the_correct_point_partition(self):
        with TemporaryDirectory() as folder:
            file = Path(folder) / "x.npz"
            a = Chunk(file, "a", (4, 7), (4, 5))
            d = np.zeros((9, 3, 2), np.float32)
            a.write(deltas=d)
            self.assertTrue(a.ready())
            self.assertFalse(Chunk(file, "a", a.gids, (5, 4)).ready())
            d[0] = np.nan
            with self.assertRaises(ValueError):
                a.write(deltas=d)


if __name__ == "__main__":
    unittest.main()
