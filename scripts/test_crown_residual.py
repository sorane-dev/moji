"""Fixed-budget retrieval and placement without held-out inputs."""

import unittest

from crown_residual import agreement, blend, layout_key, plan, preserve, retry, variants


def catalog(n):
    return [{"name": f"u{0x4E00 + i:04x}"} for i in range(n)]


class ResidualTest(unittest.TestCase):
    def test_only_indices_reach_probe(self):
        search = {
            "slots": [
                {
                    "slot": 2,
                    "code": "secret",
                    "trials": [
                        {"index": 1, "fit": {"iou": 1}},
                        {"index": 1, "previous": True},
                        {"index": 2, "paths": ["partial"]},
                    ],
                }
            ]
        }
        self.assertEqual(
            plan(search),
            [{"retained": [], "previous": []}, {"retained": [1], "previous": [2]}],
        )
        search["slots"][0]["trials"].append({"index": 2})
        with self.assertRaises(ValueError):
            plan(search)

    def test_limits_and_variants(self):
        donors = catalog(32)
        donors[0]["name"] = donors[25]["name"] + "-var-001"
        scores = {"wide": list(range(21, 1, -1)), "owned": list(range(25, 5, -1))}
        for n in range(20):
            old = [
                {"index": i, "paths": ["a", "b"] if i == 1 else ["a"]} for i in range(n)
            ]
            ids = preserve(old, scores, donors)
            self.assertEqual(len(set(ids)), n)
            self.assertLessEqual(len(set(ids) - set(range(n))), min(2, n // 4))
            if n >= 4:
                self.assertIn(0, ids)
                self.assertIn(1, ids)
                self.assertIn(25, ids)
            self.assertEqual(len(set(blend(old, scores))), n)

    def test_large_stroke_change_needs_both_first_places(self):
        donors = catalog(3)
        donors[1]["name"] = "u4e00-02@2"
        slots = [{"slot": 1, "leaders": [0, 2], "wide": [1]}]
        p = {"slot": 1, "code": "u4e00", "delta": -3}
        self.assertTrue(agreement(p, slots, donors))
        slots[0]["wide"] = [2]
        self.assertFalse(agreement(p, slots, donors))
        self.assertFalse(agreement({**p, "delta": 2}, slots, donors))
        self.assertTrue(agreement({**p, "delta": -1}, slots, donors))
        self.assertTrue(agreement(None, [], donors))

    def test_reset_has_its_own_control_and_cache_key(self):
        entry = "99:0:0:0:0:200:200:u4e00"
        trial = {"index": 1, "count": 3, "paths": ["probe"]}
        s = {
            "control": {"kage": entry + "$" + entry},
            "slot": 1,
            "leaders": [1, 2],
            "trials": [trial, {**trial, "index": 2, "fit": {}}, {**trial, "index": 3}],
        }
        new = retry({"slots": [s]}, catalog(4), [])
        self.assertEqual(
            new,
            [
                {"slot": 1, "entry": entry},
                {"slot": 1, "index": 1, "count": 3, "reset": True},
            ],
        )
        self.assertNotEqual(layout_key(new[1]), layout_key({**new[1], "reset": False}))
        self.assertEqual(retry({"slots": [s]}, catalog(4), new[:1]), new)
        s["control"]["support"] = 0.75
        self.assertEqual(retry({"slots": [s]}, catalog(4), [], weak_only=True), [])
        s["control"]["support"] = 0.74
        self.assertEqual(retry({"slots": [s]}, catalog(4), [], weak_only=True), new)

    def test_reject_altered_budget_or_unapproved_indices(self):
        slot = {"slot": 1, "control": {}, "trials": [{"index": 1, "paths": ["old"]}]}
        old = {"id": "x", "search": {"slots": [slot]}}
        orders = {"owned": [2], "pooled": [1], "wide": [1]}
        new = {
            "id": "x",
            "search": {
                "slots": [
                    {
                        **slot,
                        "orders": orders,
                        "trials": [{"index": 2, "paths": ["probe"]}],
                    }
                ]
            },
        }
        arms = variants(old, new, {1, 2}, catalog(3))
        self.assertEqual(arms["owned"]["slots"][0]["trials"][0]["index"], 2)
        with self.assertRaises(ValueError):
            variants(old, new, {1}, catalog(3))
        orders["pooled"] = []
        with self.assertRaises(ValueError):
            variants(old, new, {1, 2}, catalog(3))
