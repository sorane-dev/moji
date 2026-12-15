import unittest

from crown_compare import compare, unique, validate
from crown_pair import active_slots, decide, duplicate, flags
from crown_strokes import draw


def fit(iou, **kw):
    return {
        "links": {"joins": 0, "breaks": 0},
        "topology": {"new_counters": 0},
        "roles": ["left", "right"],
        "pairs": [],
        "pairs256": [],
        "counter_error": 0,
        "support": [0.9, 0.6],
        "shared": [0, 0],
        "iou": iou,
        "high": iou,
        "counts": [3, 3],
        "kage": "test",
        **kw,
    }


class TestPair(unittest.TestCase):
    def test_both_slots_must_be_weak(self):
        weak = {"control": {"support": 0.74}}
        self.assertTrue(active_slots([weak, weak]))
        self.assertFalse(active_slots([weak]))
        self.assertFalse(active_slots([weak, {"control": {"support": 0.75}}]))

    def test_pixel_overlap_does_not_override_topology_or_unsupported_strokes(self):
        base = fit(0.62)
        self.assertFalse(flags(fit(0.70), base, 1))
        for change in [
            {"pairs256": [[2, 3]]},
            {"shared": [0, 0.5]},
            {"counter_error": 1},
            {"support": [0.7, 0.6]},
            {"support": [0.9, 0.55]},
            {"high": 0.621},
            {"links": {"joins": 0, "breaks": 1}},
        ]:
            self.assertTrue(flags(fit(0.70, **change), base, 1))
        self.assertFalse(duplicate(fit(0.64, shared=[0.499, 0])))

    def test_held_out_request_is_separate(self):
        with self.assertRaises(ValueError):
            draw(None, [], oracle=True, paired=True)

    def test_controls_move_together_and_can_defeat_a_new_component(self):
        row = {
            "slots": [{"slot": 1, "count": 3}],
            "trials": [
                {
                    "slot": 1,
                    "index": None,
                    "fixed": [fit(0.66)],
                    "joint": [fit(0.7)],
                    "base": fit(0.6),
                },
                {"slot": 1, "index": 0, "fixed": [fit(0.68)], "joint": [fit(0.702)]},
            ],
        }
        catalog = [{"name": "u5927-04"}]
        self.assertEqual(decide(row, catalog, False)[0], 0)
        self.assertEqual(decide(row, catalog, True), (None, fit(0.70)))
        row["trials"][1]["joint"] = [fit(0.72)]
        self.assertEqual(decide(row, catalog, True)[0], 0)

    def test_renderer_pairing_and_catalog_alignment(self):
        a = {"id": "a", "reference": "img", "result": fit(0.6)}
        b = {"id": "b", "reference": "img", "result": fit(0.7)}
        with self.assertRaises(ValueError):
            validate(a, b)
        with self.assertRaises(ValueError):
            unique([a, a])
        with self.assertRaises(ValueError):
            validate(a, {**a, "result": fit(0.7, kage="other")}, fixed=True)
        with self.assertRaises(ValueError):
            compare([{"a": a}, {"a": {**a, "reference": "other"}}], ["a"])
        self.assertEqual(
            compare([{"a": a}, {"a": {**a, "result": fit(0.63)}}], ["a"])[1]["better"],
            1,
        )
