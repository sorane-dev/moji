"""Synthetic cases run without a font archive, a trained checkpoint, or a GPU."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

if __package__:
    from . import audit_gothic as audit
    from . import gothic_quality as qa
else:
    import audit_gothic as audit
    import gothic_quality as qa


class GlyphTests(unittest.TestCase):
    @staticmethod
    def boxed():
        a = np.zeros((256, 256), np.uint8)
        a[20:228, 45:220] = 255
        a[60:190, 70:200] = 0
        a[20:60, 8:22] = 255
        return a

    def test_loss_and_gain_even_at_high_iou(self):
        a = self.boxed()
        b = a.copy()
        b[:, :30] = 0
        self.assertGreater(qa.soft_iou(a, b), 0.95)
        self.assertEqual(qa.structure_error(a, b), "stroke_lost")
        self.assertEqual(qa.fit_error(a, b), "fit_stroke_lost")
        self.assertEqual(qa.fit_error(b, a), "fit_stroke_added")
        self.assertIsNone(qa.fit_error(a, a))
        self.assertEqual(qa.fit_error(b * 0, b * 0), "empty_fit")

    def test_exterior_is_not_a_counter(self):
        a = self.boxed()
        b = a.copy()
        b[:80, 107:111] = 0
        self.assertEqual(qa.structure_error(a, b), "counter_lost")
        self.assertEqual(qa.fit_error(a, b), "fit_counter_lost")
        self.assertEqual(len(qa.components(b, True)[1]), 0)

    def test_small_specks_are_not_strokes(self):
        a = self.boxed()
        b = a.copy()
        b[0:2, 0:2] = 255
        self.assertIsNone(qa.fit_error(a, b))

    def test_merging_is_separate_from_loss(self):
        a = self.boxed()
        b = a.copy()
        b[22:28, 10:60] = 255
        change = qa.compare_components(
            qa.components(a, False), qa.components(b, False), False
        )
        self.assertEqual(change, qa.Change(lost=0, merged=1))

    def test_many_components_do_not_require_quadratic_allocation(self):
        a = np.zeros((256, 256), np.uint8)
        for i in range(0, 250, 8):
            for j in range(0, 250, 8):
                a[i : i + 5, j : j + 5] = 255
        b = a.copy()
        b[:, :8] = 0
        before, after = qa.components(a, False), qa.components(b, False)
        self.assertEqual(
            qa.compare_components(before, after, False), qa.Change(lost=32, merged=0)
        )
        self.assertEqual(
            qa.compare_components(before, before, False), qa.Change(lost=0, merged=0)
        )

    def test_regression_identifiers(self):
        cases = list(audit.read_cases(audit.CASES))
        self.assertEqual(len(cases), 465)
        self.assertIn((9463, "mj007700", [0x52DD, 0xE0103]), cases)
        with TemporaryDirectory() as temp:
            path = Path(temp) / "bad.tsv"
            header = "gid\tname\tcodepoints\n"
            for contents in ("", "1\ttest\tU+4E00\n" * 2):
                path.write_text(header + contents)
                with self.assertRaises(ValueError):
                    list(audit.read_cases(path))


if __name__ == "__main__":
    unittest.main()
