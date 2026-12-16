"""Fail closed on partial, delayed, or aliased proof data."""

import unittest
from copy import deepcopy

from check_mj_prints import crosswalk
from press_proof import closure, grid_check, prune
from select_finish import cohort


class Press(unittest.TestCase):
    def test_cmap_includes_variation_sequences_and_does_not_reuse_reference_gid(self):
        standard = (0x9E9F, 0)
        other = (0x9E9F, 0xE0105)
        alias = (0x9E9F, 0xE0102)
        ref = {standard: 10, other: 23, alias: 10}
        actual = {standard: 1, other: 5, alias: 1}
        self.assertEqual(crosswalk(ref, actual, {10, 23}), {10: 1, 23: 5})
        for bad in (
            {standard: 1, other: 5},
            {**actual, other: 1},
            {**actual, alias: 7},
            {**actual, other: 0},
            {**actual, (1, 0): 3},
        ):
            with self.assertRaises(ValueError):
                crosswalk(ref, bad, {10, 23})

    def test_every_variant_across_all_cuts_is_held(self):
        linked = cohort([("a", "b"), ("c", "b")], set("abcde"))
        removed = closure(linked, {"c", "d"})
        self.assertEqual(removed, set("abcd"))
        with self.assertRaises(ValueError):
            closure(linked, {"missing"})
        for k in ({"a": "v1", "c": "v2", "e": "ok"}, {"c": "v3", "e": "ok"}):
            base = {"format": 2, "allow": k, "subset": {"c": "Book", "e": "BookFrame"}}
            before = deepcopy(base)
            out = prune(base, removed)
            self.assertEqual(base, before)
            self.assertEqual(
                out, {"format": 2, "allow": {"e": "ok"}, "subset": {"e": "BookFrame"}}
            )

    def test_reject_wrong_refit_or_hidden_site(self):
        meta = {
            "grid": [384, 0.25],
            "counts": {
                "glyphs": 2,
                "ttfSame": 1,
                "ttfCompared": 1,
                "otfCompared": 2,
                "otfAdded": 1,
            },
            "added": {"a": {"otf": [[], []]}},
            "reduced": {},
        }
        self.assertEqual(grid_check(meta, 384, 0.25, 2, "mj"), {"a"})
        for bad in [
            {**meta, "added": {}},
            {**meta, "grid": [384, 0.0]},
            {**meta, "counts": {**meta["counts"], "glyphs": 3}},
            {**meta, "counts": {**meta["counts"], "ttfCompared": 0}},
            {**meta, "reduced": {"a": {"ttf": [[], []]}}},
        ]:
            with self.assertRaises(ValueError):
                grid_check(bad, 384, 0.25, 2, "mj")
        gj = {
            "counts": {"glyphs": 9420, "ttfWorse": 1},
            "grid": [256, 0],
            "added": {"q": ["ttf"]},
        }
        self.assertEqual(grid_check(gj, 256, 0, 9420, "gj"), {"q"})
        with self.assertRaises(ValueError):
            grid_check(gj, 256, 0, 2706, "gj")


if __name__ == "__main__":
    unittest.main()
