import unittest

from mincho import PARTIAL, choose


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.d = {}
        for i, name in enumerate(("standard", "control", "guided", *PARTIAL)):
            self.d[name + "_ipa"] = 0.5 + 0.05 * i
            self.d[name + "_islands"] = 0
            self.d[name + "_holes"] = 1

    def test_noto_and_partial_strengths_do_not_rank_full_candidates(self):
        self.d.update(control_noto=1.0, guided_noto=0.0)
        self.assertEqual(choose(self.d), "guided")

    def test_island_and_counter_errors_do_not_cancel(self):
        self.d.update(guided_islands=1, guided_holes=0)
        self.assertEqual(choose(self.d), "control")

    def test_tempered_candidate_or_original(self):
        self.d.update(control_holes=2, guided_ipa=0.4, g25_islands=1)
        self.assertEqual(choose(self.d), "g50")
        self.d.update(g50_ipa=0.5, g75_holes=3)
        self.assertEqual(choose(self.d), "standard")
