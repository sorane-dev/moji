"""Label-free selection and independent assessment of the two lower parts."""

import unittest

from crown_rank import choose, diagnose, insert, proposal, reachable, result, swap


def ref(name):
    return "99:0:0:0:0:200:200:" + name


def fit(score, **kwargs):
    return {
        "iou": score,
        "high": score,
        "residual": {"excess": 3, "missing": 5, "runs": 10},
        "topology": {"new_counters": 0},
        "links": {"breaks": 1, "joins": 0},
        "safe": True,
        "support": 0.9,
        "kage": "$".join(map(ref, ["top", "u5e72", "right"])),
        **kwargs,
    }


def offer(index=0, value=0.77, **kwargs):
    return {"index": index, "count": 3, "fit": fit(value, **kwargs)}


def search(*trials):
    return {
        "original": fit(0.66),
        "slots": [
            {
                "count": 3,
                "slot": 1,
                "role": "left",
                "control": fit(0.70),
                "trials": list(trials),
            }
        ],
    }


class RankTest(unittest.TestCase):
    catalog = tuple(
        {"name": n, "deps": {n: "1:0:0:1:2:3:4"}}
        for n in ("u5de5", "u5de5-01", "u5341", "u5e72")
    )

    def test_two_resolutions_and_moved_original(self):
        for candidate in [offer(high=0.702), offer(value=0.701), offer(3)]:
            for joint in (False, True):
                self.assertIsNone(choose(search(candidate), self.catalog, joint)[0])

    def test_screen_before_ranking(self):
        for bad in [
            offer(safe=False),
            offer(support=0.69),
            offer(links={"breaks": 0, "joins": 1}),
            offer(topology={"new_counters": 1}),
            offer(residual={"missing": 12, "excess": 0, "runs": 8}),
        ]:
            case = search(bad, offer(2, 0.73))
            self.assertEqual(choose(case, self.catalog, False)[0]["index"], 0)
            self.assertEqual(choose(case, self.catalog, True)[0]["index"], 2)

    def test_tie_across_families_only(self):
        self.assertEqual(
            choose(search(offer(), offer(1)), self.catalog, True)[1], "pick"
        )
        self.assertEqual(
            choose(search(offer(), offer(2, 0.769)), self.catalog, True)[1], "tie"
        )

    def test_known_correspondence_never_overrides_primary_or_tie(self):
        low = {**offer(value=0.80, support=0.70), "previous": True}
        evidence = {(1, 0, low["fit"]["kage"])}
        self.assertIsNone(choose(search(low), self.catalog, True)[0])
        self.assertTrue(
            choose(search(low), self.catalog, True, corresponding=evidence)[0][
                "fallback"
            ]
        )
        self.assertEqual(
            choose(search(low, offer(2)), self.catalog, True, corresponding=evidence)[
                0
            ]["index"],
            2,
        )
        self.assertEqual(
            choose(
                search(low, offer(2), offer(1)),
                self.catalog,
                True,
                corresponding=evidence,
            )[1],
            "tie",
        )

    def test_decreased_errors_separate_similar_proposals(self):
        data = search(
            offer(),
            {**offer(2, 0.769, links={"breaks": 0, "joins": 0}), "wide_only": True},
        )
        self.assertEqual(choose(data, self.catalog, True, wide=False)[0]["index"], 0)
        self.assertEqual(choose(data, self.catalog, True, rerank=False)[1], "tie")
        self.assertEqual(choose(data, self.catalog, True)[0]["index"], 2)

    def test_hidden_key_only_used_to_measure(self):
        data = search(offer(), {"index": 2, "count": 2})
        p = choose(data, self.catalog, True)[0]
        self.assertEqual(result(p, [], None, {"slot": 2, "code": p["code"]}), "wrong")
        self.assertEqual(result(p, [], None, None), "unknown")
        self.assertEqual(result(p, ["u5e72", None], ["u5e72", None], None), "damage")
        families = {(k["name"], "left") for k in self.catalog}
        for name, status in (
            ("u5de5", "match"),
            ("u5341", "no_fit"),
            ("u5e72", "no_retrieval"),
            ("u4eba", "no_family"),
        ):
            self.assertEqual(diagnose(data, self.catalog, families, 1, name, p), status)

    def test_changed_jobs_prune_hidden_part_and_reject_sibling_motion(self):
        raw = "1:0:0:20:50:180:50"
        job = {
            "kage": fit(0.7)["kage"],
            "deps": {"top": raw, "u5e72": raw, "right": raw},
        }
        key = {"slot": 1, "code": "u5e72", "removed": 0}
        added, _ = insert(job, key)
        self.assertNotIn("u5e72", reachable(added)["deps"])
        self.assertEqual(added["deps"]["local-added"], raw + "$1:0:0:20:82:180:82")
        self.assertEqual(job["deps"]["u5e72"], raw)
        changed = job["kage"].replace("u5e72", "u5de5")
        trial = {
            "search": {
                "slots": [
                    {
                        "slot": 1,
                        "swaps": [
                            {"index": 3, "kage": job["kage"]},
                            {"index": 0, "kage": changed},
                        ],
                    }
                ]
            }
        }
        other, _ = swap(job, key, trial, self.catalog)
        self.assertEqual(other["kage"], changed)
        with self.assertRaises(ValueError):
            proposal(
                job,
                {"slot": 1, **offer(kage=changed.replace("right", "top"))},
                self.catalog,
            )
