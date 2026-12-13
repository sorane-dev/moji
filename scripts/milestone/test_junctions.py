import unittest

import numpy as np
from junction_report import decision
from junctions import detect
from score_junctions import check_merges, connected


class JunctionTests(unittest.TestCase):
    def setUp(self):
        self.whole = np.zeros((256, 256), np.uint8)
        self.whole[60:67, 45:191] = 255
        self.whole[17:61, 121:135] = 255
        self.split = self.whole.copy()
        self.split[57:60, 121:135] = 0

    def test_detects_either_axis_and_direction(self):
        for transform in (
            lambda a: a,
            lambda a: a.T,
            np.flipud,
            lambda a: np.flipud(a).T,
        ):
            a, b = transform(self.whole), transform(self.split)
            hits = detect(a, a, b)
            self.assertEqual(len(hits), 1)
            self.assertEqual(abs(hits[0]["bar"] - hits[0]["stem"]), 4)
            self.assertFalse(connected(b, hits[0]))
            self.assertTrue(connected(a, hits[0]))
            self.assertTrue(check_merges(b, a, hits))

    def test_neither_control_alone_can_request_a_join(self):
        a, b = self.whole, self.split
        self.assertFalse(detect(a, b, b))
        self.assertFalse(detect(b, a, b))
        # A separate control also has a gap but its bar is not identical.
        other = b.copy()
        other[62:64, 45:50] = 0
        self.assertFalse(detect(a, other, b))
        far = b.copy()
        far[48:60] = 0
        self.assertFalse(detect(a, a, far))

    def test_unrelated_merge_or_split_rejected_even_with_expected_count(self):
        a, b = self.whole, self.split
        a[130:140, 60:90] = b[130:140, 60:90] = 255
        a[130:140, 100:130] = b[130:140, 100:130] = 255
        hits = detect(a, a, b)
        self.assertTrue(check_merges(b, a, hits))
        a[130:140, 90:100] = 255
        self.assertFalse(check_merges(b, a, hits))
        a[60:67, 78:81] = 0
        self.assertFalse(check_merges(b, a, hits))

    def test_guards_are_independent_of_noto(self):
        row = {"selected_holes": "0", "selected_islands": "0", "selected_ipa": "0.81"}
        score = {
            "edits": 1,
            "unjoined": 0,
            "remaining": 0,
            "merges": 1,
            "outside_peak": 16,
            "outside": 1,
            "counters_delta": 0,
            "holes": 0,
            "islands": 0,
            "proposal_ipa": 0.82,
        }
        for value in ("", 0.1, 1.0):
            self.assertEqual(decision(row, score | {"proposal_noto": value}), "pass")
        for field, value in [
            ("outside_peak", 33),
            ("outside", 4),
            ("edits", 0),
            ("unjoined", 1),
            ("remaining", 1),
            ("merges", 0),
            ("holes", 1),
            ("counters_delta", -1),
            ("islands", 1),
            ("proposal_ipa", 0.80),
        ]:
            self.assertNotEqual(decision(row, score | {field: value}), "pass")
