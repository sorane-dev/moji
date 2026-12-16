import unittest

from hold_family import find, issues


def series(rows):
    return {
        "metadata": {"glyphs": 4},
        "freetype": [2, 14, 2],
        "checks": [
            {
                "ppem": 192,
                "tested": 3,
                "empty": 0,
                "weightLoss": 0,
                "reversed": sum(a > b or b > c for _, (a, b, c) in rows),
                "equal": sum(
                    a <= b <= c and a * c > 0 and (a == b or b == c)
                    for _, (a, b, c) in rows
                ),
                "outliers": [{"gid": k, "ink": v} for k, v in rows],
            }
        ],
    }


class Family(unittest.TestCase):
    def test_reversal_at_existing_tie_and_new_tie(self):
        base = series([(1, [1, 1, 4])])
        self.assertEqual(issues(base, base), {})
        self.assertEqual(
            issues(base, series([(1, [1, 3, 2]), (3, [1, 1, 3])])),
            {1: [[192, 1, 3, 2]], 3: [[192, 1, 1, 3]]},
        )

    def test_maps_exact_variant(self):
        ref = {(100, None): 1, (100, 0xE0100): 3, (101, None): 3}
        names = {1: "base", 3: "variation"}
        proof = {(100, None): 12, (100, 0xE0100): 4, (101, None): 4}
        self.assertEqual(find(ref, proof, names, {4}), {4: "variation"})
        for changed in ({(101, None): 12}, {(100, None): 4}):
            with self.assertRaises(ValueError):
                find(ref, proof | changed, names, {4})
        with self.assertRaises(ValueError):
            find(ref, proof, names, {99})
