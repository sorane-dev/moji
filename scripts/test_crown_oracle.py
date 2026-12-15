"""Spatial matching and isolation of the known-component benchmark."""

import unittest

from crown_oracle import (
    alignment,
    classify,
    dictionary_job,
    experiment,
    family,
    one_job,
    outcome,
    parts,
    same_alias,
    verdict,
)


def ref(name):
    return "99:0:0:0:0:200:200:" + name


def example():
    return {
        "id": "test",
        "kind": "encoded",
        "prior": {"searchable": "True"},
        "truth_names": ["u7678@2", "u76ee-01@3"],
        "truth": {
            "kage": ref("secret-cap") + "$99:0:0:0:40:198:191:secret-body",
            "deps": {
                "secret-cap": "z",
                "secret-body": ref("u7678@2") + "$" + ref("u76ee-01@3"),
                "u7678@2": "pin",
                "u76ee-01@3": "other",
            },
            "oracle": {"body": ref("u7678@2") + "$" + ref("u76ee-01@3")},
        },
        "after": {
            "id": "test",
            "kage": ref("active") + "$99:0:0:3:4:60:180:u76ee-01$" + ref("u7678-02"),
            "deps": {"active": "a", "u76ee-01": "b", "u7678-02": "c"},
        },
        "original_names": ["u76ee-01", "u7678-02"],
    }


class OracleTest(unittest.TestCase):
    def setUp(self):
        self.lr = {
            "roles": ["left", "right"],
            "bounds": [[0, 50, 90, 190], [95, 55, 200, 190]],
        }
        self.rl = {"roles": ["right", "left"]}
        self.names = ["u76ee-01@3", "u7678@2"]

    def test_swapping_both_geometry_and_order_is_allowed_but_not_names_alone(self):
        r = example()
        reason, names = alignment(r, self.lr, self.lr, self.rl)
        self.assertEqual((reason, names), ("reversed", self.names))
        good = classify(r, "after", names)
        self.assertEqual(verdict(good), "match")
        self.assertEqual([s["tag"] for s in good], ["version", "variant"])
        _, wrong = alignment(r, self.lr, self.lr, self.lr)
        self.assertEqual(verdict(classify(r, "after", wrong)), "different")

    def test_exclusions(self):
        for g, reason in [({}, "ambiguous"), ({"roles": ["bottom", "top"]}, "axis")]:
            self.assertEqual(alignment(example(), self.lr, self.lr, g), (reason, []))
        self.assertEqual(alignment(example(), self.lr, self.rl, self.lr), ("moved", []))
        self.assertEqual(verdict([]), "excluded")
        self.assertEqual(
            alignment(
                {**example(), "kind": "different_tree"}, self.lr, self.lr, self.lr
            ),
            ("different_tree", []),
        )

    def test_identity_alias_and_pinned_redirects(self):
        deps = {
            "aj1-1": ref("u76ee-01@5"),
            "u7f8a-03@5": ref("u2634c-03@2"),
            "cdp-a": ref("cdp-b"),
            "cdp-b": ref("cdp-a"),
            "aj1-2": "99:0:0:1:0:200:200:u76ee-01@5",
        }
        self.assertEqual(family("aj1-1", deps), "u76ee")
        self.assertIsNone(family("cdp-a", deps))
        self.assertIsNone(family("aj1-2", deps))
        self.assertFalse(same_alias("aj1-2", deps, "u76ee-01", {}))
        self.assertTrue(same_alias("u7f8a-03@5", deps, "u2634c-03", {}))
        r = example()
        r["truth"]["deps"]["u7678@2"] = ref("u76ee-01@5")
        r["truth"]["deps"]["u76ee-01@5"] = "different strokes"
        self.assertEqual(
            classify(r, "after", r["truth_names"])[0]["tag"], "alias_version"
        )

    def test_edit_keeps_only_ancestry(self):
        r = example()
        r["after"]["kage"] = (
            r["after"]["kage"]
            .replace("u76ee-01", "local-stroke-1")
            .replace("u7678-02", "aj1-2")
        )
        r["after"]["deps"].update({"local-stroke-1": "edit", "aj1-2": "unknown"})
        tags = classify(r, "after", self.names)
        self.assertEqual([t["tag"] for t in tags], ["edited", "unknown"])
        self.assertEqual(verdict(tags), "unknown")

    def test_no_hidden_boxes_or_other_definitions_in_fit(self):
        r = example()
        ctrl = experiment(r, self.lr, self.names, "control")
        self.assertEqual(set(ctrl["deps"]), set(r["after"]["deps"]))
        known = experiment(r, self.lr, self.names, "forced")
        self.assertEqual(known["oracle"], ctrl["oracle"])
        self.assertEqual(known["oracle"], {"anchors": self.lr["bounds"]})
        self.assertEqual(parts(known), self.names)
        self.assertEqual(set(known["deps"]), {"active", *self.names})
        self.assertNotIn("secret", str(known))
        self.assertIn("secret-body", experiment(r, self.lr, self.names, "tree")["kage"])
        fixed = one_job(r, self.lr, self.names, 2, "fixed_forced")
        self.assertEqual(fixed["kage"].split("$")[1], r["after"]["kage"].split("$")[1])
        self.assertEqual(set(fixed["deps"]), {"active", "u76ee-01", "u7678@2"})
        self.assertFalse(fixed["oracle"]["move_sibling"])
        self.assertTrue(
            one_job(r, self.lr, self.names, 2, "free_forced")["oracle"]["move_sibling"]
        )
        r["truth"]["deps"]["active"] = "conflict"
        with self.assertRaises(ValueError):
            experiment(r, self.lr, self.names, "forced")

    def test_both_scales_and_new_region_pairs(self):
        base = {
            **self.lr,
            "iou": 0.60,
            "high": 0.59,
            "links": {"joins": 1},
            "topology": {"missing_marks": 1},
            "pairs": [[2, 3]],
            "pairs256": [[3, 4]],
        }
        good = {**base, "iou": 0.62, "high": 0.61}
        self.assertEqual(outcome(good, base), "clear")
        self.assertEqual(outcome(good, base, {**base, "iou": 0.619}), "no_gain")
        self.assertEqual(outcome({**good, "high": 0.592}, base), "no_gain")
        for change in [
            {"pairs": [[1, 3]]},
            {"pairs256": [[2, 3]]},
            {"topology": {"missing_marks": 2}},
            self.rl,
        ]:
            self.assertEqual(outcome({**good, **change}, base), "flagged")

    def test_dictionary_shape_uses_the_previous_anchors_only(self):
        job = example()["after"]
        donor = {
            "name": "u7678@5",
            "deps": {"u7678@5": "catalog", "other": "unused"},
            "entry": "99:0:0:7:11:199:188:u7678@5",
        }
        trial = dictionary_job(job, self.lr, 2, donor, "case-2")
        self.assertEqual(trial["oracle"], {"slot": 2, "anchors": self.lr["bounds"]})
        self.assertEqual(trial["kage"].split("$")[-1], ref("u7678@5"))
        self.assertEqual(
            trial["deps"], {"u7678@5": "catalog", "u76ee-01": "b", "active": "a"}
        )
        self.assertIn("u7678-02", job["deps"])
        donor["deps"]["active"] = "conflict"
        with self.assertRaises(ValueError):
            dictionary_job(job, self.lr, 2, donor, "case-2")
