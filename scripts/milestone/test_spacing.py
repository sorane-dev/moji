import unittest

import numpy as np
from score_junctions import separation_problem, spacing_controls


class SpacingTests(unittest.TestCase):
    def setUp(self):
        self.reference = np.zeros((256, 256), np.uint8)
        self.reference[88:100, 50:96] = 255
        self.reference[88:100, 102:150] = 255
        self.joined = self.reference.copy()
        self.joined[88:100, 96:102] = 255
        self.contact = {"x": 99, "y": 94}

    def problem(self, ref, joined, candidate):
        return separation_problem(
            ref, joined, candidate, self.contact, spacing_controls(ref, joined)
        )

    def test_reopens_a_true_gap(self):
        self.assertIsNone(self.problem(self.reference, self.joined, self.reference))

    def test_rejects_a_cut_where_reference_has_ink(self):
        self.assertEqual(
            self.problem(self.joined, self.joined, self.reference), "unsupported"
        )

    def test_rejects_a_second_split(self):
        broken = self.reference.copy()
        broken[88:100, 120:130] = 0
        self.assertEqual(self.problem(self.reference, self.joined, broken), "partition")

    def test_rejects_a_new_join_away_from_the_target(self):
        for img in (self.joined, self.reference):
            img[55:60, 40:80] = 255
            img[55:60, 90:125] = 255
        candidate = self.reference.copy()
        candidate[55:60, 80:90] = 255
        self.assertEqual(
            self.problem(self.reference, self.joined, candidate), "partition"
        )

    def test_only_touching_in_the_reduced_image(self):
        # Leave a one pixel gap. Area downsampling reconnects these at 128px.
        joined = self.joined.copy()
        joined[88:100, 99] = 0
        self.assertIsNone(self.problem(self.reference, joined, self.reference))
