"""Tests for the offline component search. No font or generated dataset needed."""

import unittest

import numpy as np
from crown_refine import combine, comparisons, crossings, isolate
from crown_report import hit, holds, stats
from crown_search import (
    CONTINUOUS,
    CUTS,
    SPLIT,
    descriptor,
    detect,
    eligible,
    rank,
    unwrap,
)


class CrownTest(unittest.TestCase):
    def test_geometry(self):
        img = np.zeros((128, 128), dtype=np.uint8)
        self.assertIsNone(detect(img))
        self.assertFalse(descriptor(img).any())
        img[19:22, 9:119] = 255
        img[7:31, 41:48] = 255
        self.assertIsNone(detect(img))
        img[7:31, 78:85] = 255
        self.assertEqual(detect(img).name, CONTINUOUS)
        self.assertTrue(detect(img).separated)
        img[19:22, 62:67] = 0
        self.assertEqual(detect(img).name, SPLIT)
        img[30:65, 78:85] = 255
        self.assertFalse(detect(img).separated)

    def test_alias(self):
        identity = "99:0:0:0:0:200:200:"
        deps = {"a": identity + "b@1", "b@1": "1:0:0:10:20:30:40"}
        self.assertEqual(unwrap(identity + "a", deps), deps["b@1"])
        stretched = "99:0:0:0:0:200:200:a:0:10:0"
        self.assertEqual(unwrap(stretched, deps), stretched)
        self.assertEqual(unwrap(identity + "a", {"a": identity + "a"}), identity + "a")

    def test_rank_excludes_hidden_family_and_groups_variants(self):
        query = {"base": ord("草"), "kage": "jmj-q", "raw": "hidden"}

        def donor(name, char, raw="d", deps=None):
            return {"base": ord(char), "kage": name, "raw": raw, "deps": deps or {}}

        rows = [
            donor("ivs", "草"),
            donor("copy", "艸", "hidden"),
            donor("nested", "苗", deps={"u8349-j@1": "strokes"}),
            donor("a", "早"),
            donor("b", "早"),
            donor("c", "日"),
        ]
        scores = np.zeros((len(CUTS), len(rows)))
        scores[0] = [1, 0.99, 0.98, 0.8, 0.85, 0.89]
        scores[2, 3] = 0.90
        result = rank(rows, list(range(len(rows))), query, scores)
        self.assertEqual(
            [(r["donor"], r["cut"]) for r in result], [("a", CUTS[2]), ("c", CUTS[0])]
        )
        self.assertFalse(eligible(query, donor("alt", "日", deps={"foo": "hidden"})))

    def test_ties_and_abstention(self):
        row = {
            "crown": CONTINUOUS,
            "choices": [{"char": "晴", "score": 0.9}, {"char": "睛", "score": 0.9}],
            "target": "晴",
            "separated": True,
            "fit": {"quality": {"iou": 0.75, "topology": {}, "connectivity": {}}},
        }
        self.assertFalse(hit(row, 1))
        self.assertIn("次点と僅差", holds(row))
        row["choices"][1]["score"] = 0.76
        self.assertEqual(holds(row), [])
        row["target"] = "睛"
        self.assertEqual(
            holds(row), []
        )  # Ground truth must not affect the recommendation.
        row["fit"]["before"] = row["fit"]["quality"]
        missed = {"crown": None, "choices": [], "target": "晴", "separated": False}
        result = stats([row, missed])
        self.assertEqual(
            (result["total"], result["top1"], result["top5"], result["wrong_kept"]),
            (2, 0, 1, 1),
        )
        row["fit"]["quality"]["connectivity"]["joins"] = 1
        self.assertTrue(holds(row))

    def test_keep_interleaved_dot(self):
        ink = np.zeros((128, 128), np.uint8)
        ink[18:21, 8:120] = 255
        ink[8:34, 40:47] = 255
        ink[8:34, 78:85] = 255
        ink[27:47, 60:67] = 255
        ink[44:47, 20:108] = 255
        body = isolate(ink, 18)
        self.assertFalse(body[:34, 40:47].any())
        np.testing.assert_array_equal(body[27:44, 60:67], ink[27:44, 60:67])
        self.assertTrue(ink[28, 44])  # Original pixels are unchanged.
        ink[33:44, 40:47] = 255
        self.assertIsNone(isolate(ink, 18))

    def test_extra_bar_and_variant_grouping(self):
        src = np.zeros((128, 128), dtype=np.uint8)
        src[22:106, 37:45] = 255
        src[22:106, 83:91] = 255
        src[38:43, 14:114] = 255
        src[95:100, 37:91] = 255
        extra = src.copy()
        extra[64:69, 37:91] = 255
        p = crossings(src)
        q = crossings(extra)
        self.assertGreater(q[1].mean(), p[1].mean())
        row = {}
        picks = [
            {"char": "甘", "score": 0.97, "slot": 1},
            {"char": "廿", "score": 0.83, "slot": 2},
            {"char": "廿", "score": 0.9, "slot": 3},
        ]
        combine(row, picks, p, {1: q, 2: p, 3: p})
        self.assertEqual([v["slot"] for v in row["ranked"]], [3, 1])
        self.assertTrue(hit({"target": "廿", "choices": row["ranked"]}, 1))

    def test_compare_alternatives_without_ground_truth(self):
        row = {
            "slot": 20,
            "id": "x",
            "bar": 17,
            "crown": CONTINUOUS,
            "target": "first",
            "choices": [{"slot": 1, "score": 0.91}, {"slot": 2, "score": 0.81}],
            "ranked": [{"slot": 2, "structure": 0.61}, {"slot": 3, "structure": 0.57}],
        }
        jobs = list(comparisons([row]))
        self.assertEqual([j["choices"][0]["slot"] for j in jobs], [2, 3])
        row["target"] = "second"
        self.assertEqual(jobs, list(comparisons([row])))
        self.assertTrue(all("target" not in job for job in jobs))


if __name__ == "__main__":
    unittest.main()
