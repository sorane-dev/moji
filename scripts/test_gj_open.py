import unittest

from gj_open import contacts, enclosing, layers, neighborhood
from gj_reuse import choose, replace


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.raw = "1:0:0:10:10:10:40"
        self.old = "99:0:0:0:0:200:200:x@2"
        self.new = self.old.replace("x@2", "y")
        self.lib = {"deps": {"x@2": self.raw, "y": "$".join([self.raw] * 3)}}
        self.trial = {
            "indices": [0, 2, 4],
            "first": 0,
            "count": 3,
            "name": "y",
            "seed": self.new,
        }
        self.job = {
            "kage": f"{self.raw}${self.old}${self.raw}${self.raw}${self.raw}${self.old}"
        }

    def test_preserve_unselected_entries_and_versions(self):
        new = replace(self.job, self.trial, "seed", self.lib)
        self.assertEqual(new["kage"], f"{self.new}${self.old}${self.raw}${self.old}")
        self.assertEqual(new["deps"], self.lib["deps"])
        a, b = layers({"job": self.job}, {"job": new, "trial": self.trial})
        self.assertEqual((a["focus"], a["region"]), ([[0, 2, 4]], [0, 5]))
        self.assertEqual((b["focus"], b["region"]), ([[0]], [0, 3]))

    def test_invalid_or_unsafe_stroke_groups(self):
        for indices in (
            [0, 2, 2],
            [0, 3, 2],
            [0, 2],
            [0, 1, 4],
            [0, 2, 6],
            [],
            [2, 3, 4],
        ):
            with self.assertRaises(ValueError):
                replace(self.job, {**self.trial, "indices": indices}, "seed", self.lib)
        with self.assertRaises(ValueError):
            replace(
                {"kage": self.job["kage"].replace(self.old, "0:0:0:0")},
                self.trial,
                "seed",
                self.lib,
            )

    def test_same_contact_must_support_the_supergroup(self):
        def data(x):
            return {"joints": {"base": [[2, 30, x]], "skipped": [[3, 40]]}}

        ctx = {"mincho": data(0), "gothic": data(1)}
        self.assertFalse(contacts(ctx, "base"))
        self.assertEqual(contacts(ctx, "skipped"), {3})
        ctx["gothic"] = data(0)
        shapes = [{"name": "u5c71-03", "indices": [0, 7, 8, 9]}]
        self.assertEqual(enclosing(shapes, [7, 8, 9], contacts(ctx, "base")), ["u5c71"])
        self.assertFalse(enclosing(shapes, [7, 8, 9], {2}))
        self.assertFalse(enclosing(shapes, [5, 7, 8], {0}))

    def test_overlap_means_shared_strokes_not_shared_bounding_range(self):
        t = {**self.trial, "rms": 1}
        other = {**t, "indices": [1, 3, 5], "first": 1, "name": "z"}

        def status(u):
            return choose([{"trial": t}, {"trial": u}], [t, u])[0]

        self.assertEqual(status(other), "candidate")
        self.assertEqual(status({**other, "indices": [1, 3, 4]}), "overlap")
        self.assertEqual(status({**t, "indices": [0, 2, 5]}), "overlap")

    def test_finite_placement_grid(self):
        trial = {"balanced": self.new}
        entries = {t["balanced"] for t in neighborhood(trial)}
        self.assertEqual(len(entries), 240)
        self.assertFalse(any(".0:" in e or ":-0:" in e for e in entries))
        self.assertTrue(all(e.endswith(":y") for e in entries))
