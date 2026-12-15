"""Frozen candidate ordering, controlled retrieval, independent scorekeeping."""

import unittest

from crown_retrieve import combine, compare, han, restrict, rules, screened
from test_crown_rank import offer, search


class RetrievalTest(unittest.TestCase):
    def setUp(self):
        self.catalog = [
            {"name": "u5de5", "role": "left", "support": 10},
            {"name": "u5de5-g01", "role": "left", "support": 3},
            {"name": "u5de5-02", "role": "right", "support": 4},
            {"name": "u18815", "role": "left", "support": 80},
            {"name": "u79be", "role": "left", "support": 6},
        ]
        self.common, self.cjk, self.known = rules(self.catalog)

    def test_families_are_specific_to_a_role(self):
        self.assertEqual(self.known, {0, 1})
        self.assertEqual(self.cjk, {0, 1, 2, 4})
        self.assertTrue(han("u2f882"))
        self.assertTrue(han("u31350"))
        self.assertFalse(han("u0061"))

    def test_earlier_candidates_are_never_screened_out(self):
        baseline = offer(3)
        control = search(baseline)
        self.assertEqual(screened(control, set()), control)
        self.assertEqual(restrict(control, set()), control)

    def test_cannot_reattribute_extra_candidates(self):
        prior = {"id": "case", "search": search(offer())}
        with self.assertRaises(ValueError):
            combine(prior, {"id": "other", "search": search()})
        with self.assertRaises(ValueError):
            combine(prior, prior)

    def test_evaluate_each_path_with_same_controls(self):
        prior = {"id": "case", "search": search()}
        extra = {
            "id": "case",
            "search": search(
                {**offer(1, 0.78), "paths": ["rare_partial"]},
                {**offer(3, 0.87), "paths": ["rare_partial", "rare"]},
                {**offer(4, 0.82), "paths": ["rare_partial"]},
            ),
        }
        combined = combine(prior, extra)
        pools, picks, reason = compare(
            combined["search"],
            self.catalog,
            {"search": {"trials": []}},
            self.cjk,
            self.known,
        )
        self.assertEqual(reason, "pick")
        self.assertEqual(pools["base"], prior["search"])
        self.assertIsNone(picks["base"])
        self.assertIsNone(picks["partial"])
        self.assertEqual(picks["expanded"]["index"], 3)
        self.assertEqual(picks["han"]["index"], 4)
        self.assertEqual(picks["joint"]["index"], 1)
        self.assertEqual(prior["search"]["slots"][0]["trials"], [])
