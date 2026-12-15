"""Regressions for component re-search, independent of data and fonts."""

import unittest

from crown_missing import reachable, select, summarize


class MissingTest(unittest.TestCase):
    catalog = tuple({"name": name} for name in ("u7530", "u7530-j", "u7531-04"))

    def offer(self, index=0, score=0.78):
        return {
            "fit": {},
            "slot": 1,
            "donor": index,
            "support": [0.6, 0.83],
            "iou": score,
            "iou256": score - 0.01,
            "control": 0.72,
            "control256": 0.71,
        }

    def test_reject_unsupported_stroke_or_small_control_gain(self):
        for fields in ({"support": [0.4, 1.0]}, {"iou": 0.721}, {"iou256": 0.712}):
            self.assertEqual(
                select([{**self.offer(), **fields}], self.catalog), (None, False)
            )

    def test_variants_do_not_create_false_competition(self):
        top = self.offer(0, 0.78)
        self.assertEqual(
            select([self.offer(1, 0.778), top], self.catalog), (top, False)
        )
        self.assertEqual(select([top, self.offer(2, 0.778)], self.catalog), (top, True))
        self.assertEqual(select([top, self.offer(2, 0.75)], self.catalog), (top, False))

    def test_unused_original_and_unpinned_fallback_are_not_passed(self):
        root = "99:0:0:0:0:200:200:omitted"
        job = {
            "kage": root,
            "deps": {
                "omitted": "99:0:0:0:0:200:200:x@3",
                "x": "full",
                "x@3": "partial",
                "base": "full",
            },
        }
        clean = reachable(job)
        self.assertEqual(set(clean["deps"]), {"omitted", "x@3"})
        del job["deps"]["x@3"]
        with self.assertRaises(KeyError):
            reachable(job)

    def test_unknown_does_not_count_as_a_match(self):
        record = {
            "roles": "left right",
            "comparable": False,
            "original_match": False,
            "regions": 1,
            "trials": 1,
            "covered": True,
            "safe": True,
            "changed": True,
            "tied": False,
            "match": None,
            "pair_match": None,
        }
        stats = summarize([record])
        self.assertEqual(stats["after_margin"]["unknown"], 1)
        self.assertEqual(stats["after_margin"]["match"], 0)
        self.assertEqual(stats["wrong_to_correct"], 0)


if __name__ == "__main__":
    unittest.main()
