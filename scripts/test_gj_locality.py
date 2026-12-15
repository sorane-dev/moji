import unittest
from types import SimpleNamespace

from gj_contacts import Boundary
from gj_locality import compare, location, score, seeded_probes, without_family
from gj_reuse import prefer_replayed


def hit(name, indices, replayed=False, rms=1.5):
    return {
        "name": name,
        "indices": indices,
        "replayed": replayed,
        "rms": rms,
        "bounded": False,
        "seed": "ref",
    }


class LocalityTests(unittest.TestCase):
    def setUp(self):
        self.case = {"indices": [1, 3, 4], "expected": "u5fc4-01@9"}
        self.match = hit("u5fc4-j", [1, 3, 4], True, 0.04)
        self.other = hit("u8279-03", [0, 2, 5])
        self.shared = hit("u5fc4-01", [1, 3, 4, 6], True, 0.05)

    def test_family_removal_is_independent_of_position_and_version(self):
        hits = [self.match, self.other, self.shared, hit("u5fc4-02@5", [5, 6, 7])]
        self.assertEqual(without_family(hits, self.case["expected"]), [self.other])
        self.assertEqual(len(hits), 4)

    def test_score_distinguishes_wrong_family_partial_and_disjoint(self):
        self.assertEqual(score(self.case, self.match), "match")
        self.assertEqual(score(self.case, None), "held")
        self.assertEqual(score(self.case, self.shared), "overlap")
        self.assertEqual(score(self.case, self.other), "disjoint")
        self.assertEqual(score(self.case, dict(self.match, name="u8279-03")), "family")

    def test_veto_independent_location_uses_actual_strokes(self):
        self.assertEqual(location(None, [self.match]), "unresolved")
        self.assertEqual(location(dict(self.other, bounded=True), []), "bounded")
        self.assertEqual(location(self.match, [self.shared, self.other]), "replayed")
        self.assertEqual(location(self.other, [self.match]), "other_replayed")
        self.assertEqual(
            location(self.match, [dict(self.other, replayed=True)]), "other_replayed"
        )
        self.assertEqual(
            location(self.other, [dict(self.match, replayed=False, bounded=True)]),
            "other_near",
        )
        self.assertEqual(
            location(self.other, [dict(self.match, replayed=False, bounded=False)]),
            "approximate",
        )

    def test_remove_before_both_dictionary_stages(self):
        graph = Boundary({"strokes": list(range(6)), "boxes": [], "edges": []})
        hits = [[self.match, self.other]]
        (row,) = compare(
            None, [self.case], [{}], [graph], hits, hits, {self.match["name"]}, True
        )
        self.assertEqual(row["baseline"], "disjoint")
        self.assertEqual(row["stretch"], "disjoint")
        self.assertEqual(row["bounded"], "held")
        self.assertEqual(row["strict"], "held")
        self.assertEqual(row["location"], "approximate")

    def test_joint_fit_is_bounded_but_not_precise(self):
        joint = dict(self.other, joint=True)
        self.assertEqual(location(joint, [joint]), "bounded")
        self.assertEqual(location(self.match, [joint]), "replayed")
        self.assertEqual(
            location(dict(self.match, replayed=False), [joint]), "other_near"
        )

    def test_remove_family_before_preferring_precise_fit(self):
        backup = dict(self.other, joint=True, indices=self.match["indices"])
        separate = dict(self.other, joint=True)
        self.assertEqual(
            prefer_replayed([backup, self.match, separate]), [self.match, separate]
        )
        graph = Boundary({"strokes": list(range(6)), "boxes": [], "edges": []})
        hits = [[self.match, backup]]
        (row,) = compare(
            SimpleNamespace(noisy_stretch=True),
            [self.case],
            [{}],
            [graph],
            hits,
            hits,
            {self.match["name"]},
            True,
        )
        self.assertEqual(row["bounded"], "family")
        self.assertEqual(row["strict"], "held")

    def test_seeded_probes_change_coordinates_only(self):
        raw = "1:0:2:10:20:30:40$99:0:0:0:0:200:200:frame$0:0:0$1:2:0:50:60:70:80"
        job = {"kage": raw}
        case = dict(self.case, mode="flat_gap", id="a", position=1)
        cases, probes = seeded_probes(
            [case, dict(case, mode="jitter_gap")], [job, job], [11, 37]
        )
        self.assertEqual([c["mode"] for c in cases], ["random_11", "random_37"])
        self.assertEqual(probes, seeded_probes([case], [job], [11, 37])[1])
        self.assertNotEqual(probes[0]["kage"], probes[1]["kage"])
        rows = probes[0]["kage"].split("$")
        self.assertEqual(rows[1:3], raw.split("$")[1:3])
        for i in (0, 3):
            src = raw.split("$")[i].split(":")
            dst = rows[i].split(":")
            self.assertEqual(src[:3], dst[:3])
            error = [abs(float(u) - float(v)) for u, v in zip(src[3:], dst[3:])]
            self.assertGreater(max(error), 0)
            self.assertLessEqual(max(error), 2)
