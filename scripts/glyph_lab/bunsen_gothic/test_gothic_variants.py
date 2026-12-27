"""IVS contour checks are independent of cmap and HarfBuzz mapping checks."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

if __package__:
    from . import gothic_variants as variants
else:
    import gothic_variants as variants


class Font:
    def getBestCmap(self):
        return {65: "a", 66: "b"}

    def getGlyphID(self, name):
        return {"a": 1, "alt": 2, "b": 3}[name]

    def __getitem__(self, tag):
        assert tag == "cmap"
        return SimpleNamespace(
            tables=[
                SimpleNamespace(format=12),
                SimpleNamespace(
                    format=14,
                    uvsDict={
                        10: [(65, None), (66, "b")],
                        11: [(65, "alt")],
                        12: [(65, "alt")],
                    },
                ),
            ]
        )


class IVSTests(unittest.TestCase):
    def test_alias_and_default_do_not_count_twice(self):
        self.assertEqual(variants.grouped(Font()), {65: [1, 2]})

    def test_one_weight_can_collapse_while_every_mapping_is_identical(self):
        g = {65: [1, 2], 66: [1, 2]}
        old = {w: "ref" for w in variants.SIZES}
        new = {**old, 600: "flat"}

        def mask(face, i, pad):
            a = np.zeros((30, 30), np.uint8)
            a[4:25, 6:16] = 255
            if i == 2 and face != "flat":
                a[21:25, 16:25] = 255
            return a

        with patch.object(variants, "render", side_effect=mask):
            result = variants.compare(g, "source", old, new)
        self.assertEqual(result["pairs"], 2)
        self.assertEqual(result["distinct_pairs"], 1)
        self.assertEqual(result["weights"][600]["identical"], 2)
        self.assertEqual([v["weight"] for v in result["issues"]], [600, 600])

    def test_original_aliases_and_small_variations_are_reported_separately(self):
        self.assertIsNone(variants.problem(0, 0.3, 0))
        self.assertIsNone(variants.problem(0.3, 0, 0))
        self.assertIsNone(variants.problem(0.3, 0.001, 0.00001))
        self.assertEqual(variants.problem(0.01, 0.3, 0.0007), "collapsed")
        self.assertEqual(variants.problem(0.001, 0.003, 0.0), "identical")
        self.assertIsNone(variants.problem(0.02, 0.4, 0.01))
