"""Placement controls, blinded restarts and structural rejection."""

import unittest

from crown_place import decide, eligible, layouts
from test_crown_rank import fit, offer, ref, search


class PlacementTest(unittest.TestCase):
    donors = tuple(
        {"name": name} for name in ("u6728-04", "u5927-04", "u18869", "u79be-01")
    )
    prior = ("u8279", "u5e72", "u53e3")

    def decisions(self, trial, options):
        return decide(
            trial,
            {"placements": options},
            self.donors,
            {"search": {"trials": []}},
            self.prior,
        )[1]

    def test_order_and_distinct_donors(self):
        data = search(offer(0, 0.71), offer(1, 0.74), offer(0, 0.75))
        jobs = layouts(data, self.donors)
        self.assertNotIn("index", jobs[0])
        self.assertEqual([r["index"] for r in jobs[1:]], [0, 1])

    def test_restart_requires_both_searches_and_nearby_start(self):
        def missed(i, score, paths):
            return {"index": i, "count": 4, "seed": score, "paths": paths}

        paths = ["partial", "deeper"]
        data = search(
            missed(0, 0.63, paths), missed(1, 0.61, ["partial"]), missed(3, 0.59, paths)
        )
        self.assertEqual(
            layouts(data, self.donors)[1:], [{"index": 0, "count": 4, "slot": 1}]
        )
        options = [
            {"slot": 1, "id": 0, "index": 0, "count": 4, "fits": [fit(0.77, rank=1)]}
        ]
        p = self.decisions(data, options)
        self.assertIsNone(p["multiple"])
        self.assertTrue(p["joint"]["restart"])

    def test_original_cannot_become_an_easier_control_at_either_size(self):
        for update in (fit(0.75, high=0.65), fit(0.65, high=0.75)):
            got = self.decisions(
                search(offer(1, 0.752)), [{"slot": 1, "fits": [update]}]
            )
            self.assertIsNotNone(got["base"])
            self.assertIsNone(got["joint"])

    def test_rescue_only_after_structural_failure(self):
        def picks(**kwargs):
            options = [
                {
                    "id": 0,
                    "slot": 1,
                    "index": 0,
                    "entry": ref("u6728-04"),
                    "count": 4,
                    "fits": [fit(0.81, rank=1, **kwargs), fit(0.8, rank=2)],
                }
            ]
            return self.decisions(search(offer(1, 0.76)), options)

        for bad in (
            {"safe": False},
            {"links": {"breaks": 0, "joins": 1}},
            {"topology": {"new_counters": 1}},
        ):
            p = picks(**bad)
            self.assertEqual(p["best"]["index"], 1)
            self.assertEqual(p["joint"]["index"], 0)
            self.assertEqual(p["joint"]["fit"]["rank"], 2)
        low = picks(support=0.70)
        self.assertEqual(low["broad"]["index"], 0)
        self.assertEqual(low["joint"]["index"], 1)

    def test_prior_edit_preserves_family_but_synthetic_edits_are_blind(self):
        slot = search()["slots"][0]
        prior = ("u8279", "u6728", "u53e3")
        for name, want in [
            ("local-stroke-1-4", False),
            ("local-omission", True),
            ("local-added", True),
            ("u5de5", True),
        ]:
            slot["control"]["kage"] = "$".join(map(ref, ["top", name, "right"]))
            self.assertEqual(eligible(slot, {"index": 0}, self.donors, prior), want)
            self.assertFalse(eligible(slot, {"index": 2}, self.donors, prior))
