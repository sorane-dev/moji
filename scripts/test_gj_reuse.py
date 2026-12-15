import unittest

from gj_reuse import choose, controls, library, locked, regressions, replace


class ReuseTests(unittest.TestCase):
    def test_reviewed_even_after_a_later_edit(self):
        item = {
            "source_reference": "model+mincho-v5-review+xfix",
            "reviewer_status": "high_confidence",
        }
        self.assertTrue(locked(item))
        self.assertTrue(
            locked({"source_reference": "model", "reviewer_status": "approved"})
        )
        self.assertFalse(
            locked({"source_reference": "draft", "reviewer_status": "needs_review"})
        )

    def test_reject_dependency_conflict_without_polluting_other_jobs(self):
        doc = {
            "dependencies": {"x@2": "a"},
            "items": [{"kage": "99:0:0:0:0:200:200:x@2"}],
        }
        lib, original, blocked = library(
            doc, [{"name": "y", "eligible": True, "deps": {"y": "new", "x@2": "b"}}]
        )
        self.assertEqual(blocked, {"y"})
        self.assertEqual(original, {"x@2"})
        self.assertEqual(lib["deps"], {"x@2": "a"})

    def test_surgery_preserves_every_other_entry(self):
        a = "1:0:0:40:12:80:12"
        b = "99:0:0:0:0:200:200:x@2"
        job = {"kage": f"{b}${a}${a}${a}${a}"}
        t = {"first": 1, "count": 3, "name": "y", "seed": b.replace("x@2", "y")}
        lib = {"deps": {"x@2": a, "y": "$".join([a] * 3), "unused": a}}
        new = replace(job, t, "seed", lib)
        self.assertEqual(new["kage"], "$".join([b, t["seed"], a]))
        self.assertEqual(set(new["deps"]), {"x@2", "y"})
        for change in [
            {"first": 0},
            {"seed": b},
            {"seed": t["seed"] + "$" + a},
            {"first": 3},
        ]:
            with self.assertRaises(ValueError):
                replace(job, {**t, **change}, "seed", lib)

    def test_homographs_and_overlapping_regions_are_held(self):
        mouth = {"name": "u53e3-j", "rms": 0, "first": 1, "count": 4}
        frame = {**mouth, "name": "u56d7-j"}
        self.assertEqual(choose([{"trial": mouth}], [mouth, frame])[0], "ambiguous")
        self.assertEqual(
            choose([{"trial": mouth}], [mouth, {**mouth, "name": "u53e3-01"}])[0],
            "candidate",
        )
        self.assertEqual(
            choose([{"trial": mouth}, {"trial": {**frame, "first": 2}}], [])[0],
            "overlap",
        )
        record = controls(
            [
                {
                    "id": "a",
                    "controls": [
                        {
                            "expected": "u56d7-j",
                            "position": 0,
                            "flat": [mouth, frame],
                            "jitter": [],
                        }
                    ],
                }
            ]
        )[0]
        self.assertEqual(
            (record["flat_raw"], record["flat"], record["jitter"]),
            ("wrong", "ambiguous", "miss"),
        )

    def test_each_resolution_and_style_must_pass(self):
        base = {
            "links": {},
            "topology": {},
            "pairs": [],
            "pairs256": [],
            "iou": 0.82,
            "high": 0.8,
            "small": 0.72,
            "counter_error": 0,
            "landmarks": 1,
            "status": "high_confidence",
            "cross": {"gothic_gaps": 0},
            "strokes": 12,
        }
        self.assertFalse(regressions(base, base))
        for change in [
            {"high": 0.79},
            {"small": 0.71},
            {"counter_error": 1},
            {"landmarks": 2},
            {"pairs256": [[1, 3]]},
            {"cross": {"gothic_gaps": 1}},
            {"status": "needs_review"},
            {"strokes": 11},
        ]:
            self.assertTrue(regressions({**base, "iou": 0.93, **change}, base))
