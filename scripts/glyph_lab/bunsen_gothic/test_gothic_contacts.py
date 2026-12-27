"""Detect both false contacts and missing intended joins in standard and dense forms."""

from __future__ import annotations

import unittest

import cv2
import numpy as np

if __package__:
    from . import gothic_bench as bench
    from . import gothic_contacts as contacts
    from . import gothic_train as training
    from . import gothic_views as views
    from .gothic_quality import components
else:
    import gothic_bench as bench
    import gothic_contacts as contacts
    import gothic_train as training
    import gothic_views as views
    from gothic_quality import components


def strokes():
    a = np.zeros((256, 256), np.uint8)
    a[30:180, 30:70] = 255
    a[30:180, 76:90] = 255
    a[30:180, 140:160] = 255
    return a


class ViewTests(unittest.TestCase):
    def test_undo_the_shift_and_preserve_edges(self):
        stack = np.zeros((3, 32, 32), dtype=np.uint8)
        stack[:, 10:14, 22:25] = 255
        stack[1, 0, 3] = 29
        batches = []

        def infer(x):
            batches.append(len(x))
            y = x.copy()
            y[:, 0, 0] = 7
            if len(y) == 3:
                y[2, 0, 3] = 65
            return y

        result = views.average(infer, stack)
        self.assertEqual(batches, [3, 1, 1, 1])
        np.testing.assert_array_equal(result[:, 10:14, 22:25], stack[:, 10:14, 22:25])
        self.assertEqual(result[1, 0, 3], 29)
        self.assertEqual(result[2, 0, 3], 65)
        self.assertEqual(views.shift(stack, 0, -2)[1, -2, 3], 0)

    def test_shifted_predictions_average_in_a_wide_accumulator(self):
        a = np.zeros((1, 32, 32), np.uint8)
        a[0, 10, 11] = 1

        def infer(x):
            _, y, _ = np.nonzero(x)
            return np.where(x > 0, 240 + y[0], 0).astype(np.uint8)

        result = views.average(infer, a)
        self.assertEqual(np.count_nonzero(result), 1)
        self.assertEqual(
            int(result[0, 10, 11]),
            round(250 + sum(y for x, y in views.PHASES) / len(views.PHASES)),
        )


class ContactTests(unittest.TestCase):
    def test_weight_both_polarities_of_a_right_angle(self):
        box = np.zeros((256, 256), np.uint8)
        box[60:132, 77:166] = 255
        field = training.right_angles(box)
        for x in (77, 166):
            for y in (60, 132):
                self.assertGreater(field[y, x], 220)
        self.assertEqual(field[60, 110], 0)
        self.assertEqual(field[100, 77], 0)
        self.assertFalse(training.right_angles(np.zeros_like(box)).any())
        np.testing.assert_allclose(training.right_angles(255 - box), field, atol=2)
        with self.assertRaisesRegex(ValueError, "positive boost"):
            training.train(None, None, None, corners=True)
        with self.assertRaisesRegex(ValueError, "single emphasis"):
            training.train(None, None, None, corners=True, enclosed=True, boost=1)

    def test_emphasis_needs_two_close_substantial_components(self):
        a = strokes()
        field = contacts.emphasis(a)
        self.assertGreater(field[70, 72], 160)
        self.assertEqual(field[70, 112], 0)
        self.assertEqual(field[190, 50], 0)
        a[100, 60:80] = 255
        a[80, 93] = 255
        self.assertFalse(contacts.emphasis(a).any())
        with self.assertRaisesRegex(ValueError, "positive boost"):
            training.train(None, None, None, separators=True)
        with self.assertRaisesRegex(ValueError, "single emphasis"):
            training.train(None, None, None, enclosed=True, separators=True, boost=1)

    def test_ignore_intentional_contact_but_count_every_false_pair(self):
        a = strokes()
        b = a.copy()
        b[80:90, 60:80] = 255
        c = b.copy()
        c[80:90, 80:150] = 255
        same = contacts.contact_errors(a, b, b)
        self.assertEqual(same["joined"], 1)
        self.assertEqual(same["false_join"], 0)
        self.assertEqual(same["false_split"], 0)
        self.assertEqual(contacts.contact_errors(a, b, c)["false_join"], 2)
        self.assertEqual(contacts.contact_errors(a, b, a)["false_split"], 1)
        lost = b.copy()
        lost[:, 120:] = 0
        self.assertEqual(contacts.contact_errors(a, b, lost)["contact_missed"], 1)
        self.assertEqual(contacts.contact_errors(a, b, lost)["false_split"], 0)

    def test_dense_assignment_and_empty_target(self):
        a = np.zeros((256, 256), np.uint8)
        a[5::10, 5::10] = 255
        a = cv2.dilate(a, np.ones((5, 5), np.uint8))
        ref = components(a, False)
        ids = contacts.assign(ref, a)
        self.assertGreater(len(ids), 256)
        self.assertEqual(contacts.pairs(ids), 0)
        self.assertFalse(contacts.assign(ref, np.zeros_like(a)).any())

    def test_better_overlap_alone_cannot_hide_a_new_contact(self):
        row = {
            "group": 1,
            "cp": 0x4E00,
            "raw": 0.6,
            "status": "standard",
            "mass": 1.0,
            "stroke": 0,
            "lost": False,
            "counter": 0,
            "merged": 0,
            "far": 0,
            **{f"iou{s}": 0.6 for s in bench.SIZES},
        }
        old = {"sample": {}, "rows": [row.copy()]}
        row.update(joined=1, false_join=0, false_split=0, contact_missed=0)
        left = {"sample": {}, "rows": [row]}
        improved = {**row, **{f"iou{s}": 0.7 for s in bench.SIZES}}
        right = {"sample": {}, "rows": [improved]}
        self.assertEqual(
            bench.compare(old, right)["review"], ["missing_contact_baseline"]
        )
        self.assertEqual(bench.compare(left, right)["review"], [])
        improved.update(joined=2, false_join=1)
        self.assertEqual(bench.compare(left, right)["review"], ["false_join"])
        improved.pop("false_split")
        with self.assertRaises(ValueError):
            bench.compare(left, right)


if __name__ == "__main__":
    unittest.main()
