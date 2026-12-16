"""Negative tests for the frozen trial catalogs and the small-size probes."""

import base64
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from finish_plan import save
from trial_catalog import (
    CAT,
    PATCHES,
    digest,
    edited,
    grouping,
    hashfile,
    setup,
    variant,
)
from trial_prints import check_input, differences, stable_intersection, survives, views
from trial_review import draft, evidence, loss, priority
from trial_summary import judge


def stroke():
    old = "1:0:0:4:5:8:5"
    prefix = "99:0:0:0:0:200:200:test$"
    new = "1:0:0:3.5:5:8:5"
    name = "jgj-000001"
    item = {
        "figure_name": "GJ000001",
        "glyphwiki_name": name,
        "kage": prefix + old,
        "reviewer_status": "high_confidence",
        "quality": {"iou": 0.9, "status": "HighConfidence"},
        "provisional_codepoint_hex": "U+100000",
    }
    digest0 = digest(prefix + new)
    return item, {
        "name": name,
        "figure": "GJ000001",
        "cp": "U+100000",
        "status": "high_confidence",
        "id": "GJ000001-" + digest0,
        "candidate": digest0,
        "source": digest(prefix + old),
        "before": old,
        "after": new,
        "entry": 1,
    }


class Catalog(unittest.TestCase):
    def test_frozen_dependency_and_status(self):
        item, c = stroke()
        data = {"items": [item], "dependencies": {"test": "1:0:0:2:5:190:5"}}
        before = deepcopy(data)
        out = variant(data, {c["name"]: c})
        self.assertEqual(before, data)
        self.assertEqual(out["dependencies"], data["dependencies"])
        trial = out["items"][0]
        self.assertNotIn("quality", trial)
        self.assertEqual(trial["reviewer_status"], "needs_review")
        self.assertEqual(digest(trial["kage"]), c["candidate"])

    def test_stale_or_extra_strokes(self):
        item, c = stroke()
        for field, val in (
            ("entry", -1),
            ("entry", 0),
            ("entry", True),
            ("source", ""),
            ("candidate", ""),
            ("before", "x"),
            ("after", c["before"]),
            ("after", "1:0:0:2:5:8:5$1:0:0:2:4:8:4"),
            ("status", "approved"),
            ("after", "1:0:0:nan:5:8:5"),
            ("after", "1:0:0:2:5:999:5"),
        ):
            with self.assertRaises(ValueError):
                edited(item, {**c, field: val})
        with self.assertRaises(ValueError):
            grouping([{"change": c}, {"change": c}])
        self.assertEqual(
            len(grouping([{"change": c}, {"change": {**c, "id": "other"}}])), 2
        )

    def test_stale_proof_and_public_overlay_collision(self):
        item, c = stroke()
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            cat = d / "source.json"
            save(cat, {"items": [item], "dependencies": {}})
            edits = d / "changes.json"
            save(
                edits,
                {
                    "schema": 1,
                    "review_only": True,
                    "catalog": hashfile(cat),
                    "cases": [{"change": c}],
                },
            )
            patch = d / "patch.json"
            save(patch, {"patches": [{"kage_name": c["name"]}]})
            with self.assertRaises(ValueError):
                setup(cat, edits, patch, d / "trial")
            save(patch, {"patches": []})
            out = d / "trial"
            setup(cat, edits, patch, out)
            with self.assertRaises(ValueError):
                setup(cat, edits, patch, out)
            self.assertEqual(
                check_input(out, cat, edits, patch)[1][0x100000]["change"], c
            )
            (out / "unapproved-1.json").write_text("{}")
            with self.assertRaises(ValueError):
                check_input(out, cat, edits, patch)

    def test_same_count_different_location_is_not_a_repair(self):
        a = {"kind": "new_counters", "rect": [1, 1, 3, 3]}
        b = {"kind": "new_counters", "rect": [5, 5, 8, 8]}
        self.assertEqual(stable_intersection([[a], [b]]), [])
        self.assertEqual(stable_intersection([[a, b], [b]]), [b])

    def test_merged_marks_and_white_loss_are_measured_by_identity(self):
        ref = np.zeros((22, 22), np.uint8)
        ref[5:10, 5:10] = 255
        ref[6:9, 6:9] = 0
        ref[5:10, 13:17] = 255
        map_ = views((ref, 16, 16), 16, 16)
        before = survives(ref, 128, map_)
        self.assertEqual(before["ink"].tolist(), [True, True])
        self.assertEqual(before["white"].tolist(), [True])
        after = ref.copy()
        after[7, 5:15] = 255
        after[6:9, 6:9] = 255
        after[12:16, 5:10] = 255
        after[13:15, 6:9] = 0
        found = survives(after, 128, map_)
        self.assertEqual(found["ink"].tolist(), [False, False])
        self.assertEqual(found["white"].tolist(), [False])
        empty = views((np.zeros_like(ref), 16, 16), 16, 16)
        self.assertEqual(survives(ref, 128, empty)["white"].size, 0)

    def test_one_size_with_many_alerts_stays_one_size(self):
        alerts = [
            ("regular/grid", 11, 64, "white", 3, "gained"),
            ("regular/grid", 11, 64, "ink", 1, "lost"),
            ("regular/grid", 11, 102, "ink", 1, "lost"),
            ("regular/otf", 11, 102, "ink", 1, "lost"),
        ]
        self.assertEqual(loss(alerts), 2)
        self.assertEqual(loss(alerts[:1]), 0)
        with self.assertRaises(ValueError):
            loss([("regular/grid", 10, 102, "ink", 0, "lost")])

    def test_reference_indices_survive_size_filtering(self):
        ref = np.zeros((38, 38), np.uint8)
        ref[6, 6] = 255
        ref[16:26, 16:26] = 255
        old = np.zeros((22, 22), np.uint8)
        old[10:14, 10:14] = 255
        result = differences(old, old * 0, (ref, 29, 32), 16, 16)
        self.assertEqual(
            {(i, k, d) for _, k, i, d in result["changes"]}, {(2, "ink", "lost")}
        )
        self.assertEqual(result["ink"]["lost"], 3)

    def test_weight_reversal_is_never_hidden_by_a_better_total(self):
        v = {"events": [], "missing": [], "warnings": [], "expected": ["junction"]}
        a = {"before": [[1, 2, 3]] * 3, "after": [[1, 2, 3], [2, 2, 3], [2, 3, 1]]}
        result = judge({"gothic": v}, {"grid": a})
        self.assertEqual(
            result["nonIncreasing"]["after"], [["grid", 192], ["grid", 512]]
        )

    def test_review_only_first_edit_and_two_colliding_tile_ids(self):
        root = Path(__file__).resolve().parents[1]
        folder = root / "docs/trial-catalog"
        book = root / CAT
        changes, table, web = evidence(folder, book, root / PATCHES)
        ordered = list(priority(table, web))
        shortlisted = [r for r in ordered if not r["flags"]]
        self.assertEqual([r["id"][:17] for r in shortlisted], ["GJ006562-3cb48eb5"])
        self.assertEqual(len(ordered), 11)
        ids = set()
        for row in ordered:
            case = changes[row["id"]]
            item = draft(book, case, row, folder / "table.json")
            payload = item["studio"]
            self.assertTrue(item["review_only"])
            self.assertTrue(payload["id"].startswith("proof-"))
            self.assertNotIn(payload["id"], ids)
            ids.add(payload["id"])
            decoded = base64.urlsafe_b64decode(item["url"].split("#import=")[1] + "===")
            self.assertEqual(json.loads(decoded), payload)
            self.assertEqual(payload["ref_name"], row["id"][:8])
            self.assertEqual(digest(payload["kage"]), case["change"]["candidate"])
        with self.assertRaises(ValueError):
            evidence(folder, book, folder / "table.json")


if __name__ == "__main__":
    unittest.main()
