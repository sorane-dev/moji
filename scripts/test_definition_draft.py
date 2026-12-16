"""Small self-contained tests. Do not distribute catalog or font data."""

import base64
import json
import unittest
from hashlib import sha256
from urllib.parse import urlparse

from definition_draft import Review, digest, replay


def encode(doc):
    return json.dumps(doc, ensure_ascii=False).encode()


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.before = "1:12:13:49.5:112:49.5:150"
        self.after = "1:12:13:49.5:112:49.5:149"
        self.edit = {
            "entry": 0,
            "point": 1,
            "before": self.before,
            "after": self.after,
            "shift": [0, -1],
        }
        self.ref = "99:0:0:10:10:90:90:tiny@3:0:0:0"
        self.figure = "GJ001234"
        self.raw = self.before + "$" + self.ref
        self.item = {
            "figure_name": self.figure,
            "kage": self.raw,
            "glyphwiki_name": "jgj-001234",
            "reviewer_status": "needs_review",
            "provisional_codepoint_hex": "U+F1234",
        }
        self.catalog = {
            "items": [self.item],
            "dependencies": {
                "tiny": self.before,
                "tiny@3": self.after,
                "other": self.after,
            },
        }
        self.tile = 0xE001
        self.proof = {"improvements": ["regular/ttf", "regular/cff"], "regressions": []}
        self.candidate = {
            "tile": self.tile,
            "candidate": digest(self.after + "$" + self.ref),
            "edit": self.edit,
        }
        self.row = {
            "figure": self.figure,
            "name": "jgj-001234",
            "status": "needs_review",
            "original": digest(self.raw),
            "cp": 0xF1234,
            "eligible": True,
            "proposals": [dict(self.candidate, proof=self.proof)],
        }
        self.info = dict(
            self.candidate,
            figure=self.figure,
            name=self.row["name"],
            status="needs_review",
            original=self.row["original"],
            result="stable",
            hits={"regular": 12},
            stable=[["regular", "new_counters"]],
            grids=6,
            joins={},
            added=[],
        )
        self.grids = [
            [256, 0],
            [512, 0],
            [512, 0.5],
            [384, 0.25],
            [768, 0],
            [1024, 0.75],
        ]

    def packets(self):
        catalog = encode(self.catalog)
        report = encode(
            {
                "source": sha256(catalog).hexdigest(),
                "format": getattr(self, "version", 1),
                "review_only": True,
                "rows": [self.row],
            }
        )
        checks = encode(
            {
                "report": sha256(report).hexdigest(),
                "format": getattr(self, "version", 1),
                "items": [self.info],
                "grids": self.grids,
            }
        )
        return catalog, report, checks

    def draft(self):
        return Review(*self.packets()).draft(self.figure, self.tile)

    def test_import_is_separate_and_reversible(self):
        draft = self.draft()
        self.assertEqual(draft["before"], self.raw)
        self.assertEqual(draft["status_before"], "needs_review")
        self.assertEqual(self.item["kage"], self.raw)
        url = urlparse(draft["url"])
        self.assertEqual(url.path, "/kage-editor/")
        self.assertFalse(url.query or url.netloc)
        payload = url.fragment.removeprefix("import=")
        obj = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        self.assertEqual(obj, draft["studio"])
        self.assertEqual(obj["kage"], self.after + "$" + self.ref)
        self.assertEqual(obj["style"], "mincho")
        self.assertEqual(obj["deps"], {"tiny@3": self.after})
        self.assertTrue(obj["id"].startswith("proof-GJ001234-"))
        self.assertEqual(obj["ref_name"], self.figure)

    def test_catalog_evidence_cannot_be_mixed(self):
        catalog, report, checks = self.packets()
        with self.assertRaisesRegex(ValueError, "catalog changed"):
            Review(catalog + b" ", report, checks)
        with self.assertRaisesRegex(ValueError, "mismatched"):
            Review(catalog, report + b" ", checks)
        self.row["proposals"].append(self.row["proposals"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.draft()

    def test_reject_changed_status_and_definition(self):
        self.row["status"] = self.item["reviewer_status"] = "approved"
        with self.assertRaisesRegex(ValueError, "eligible"):
            self.draft()
        self.row["status"] = self.item["reviewer_status"] = "needs_review"
        self.item["kage"] = self.after
        with self.assertRaisesRegex(ValueError, "definition changed"):
            self.draft()

    def test_no_import_for_partial_or_failed_check(self):
        for change in (
            {"added": [["regular", "otf", 512, 0]]},
            {"hits": {"regular": 11}},
            {"result": "sensitive"},
            {"candidate": digest("wrong proposal")},
            {"grids": 4},
            {"stable": [["regular", "unknown"]]},
            {"stable": [["regular", "junction"]], "joins": {"regular/4/4/6/4": 11}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                old = self.info
                self.info = {**old, **change}
                try:
                    self.draft()
                finally:
                    self.info = old
        self.proof["regressions"].append("light/cff/iou")
        with self.assertRaisesRegex(ValueError, "new warnings"):
            self.draft()

    def component(self):
        self.version = 2
        trial = {
            "tile": self.tile,
            "fit": {"draft": {"id": "lr-005"}, "kage": "two hypothetical parts"},
            "spacing": {"origin": [0, 1], "kage": self.before + "$" + self.after},
            "passes_existing_rule": True,
            "proof": self.proof,
            "graft": {
                "kind": "along",
                "insert": self.after,
                "kage": self.after + "$" + self.ref,
                "remove": [0],
                "witness": [1],
            },
        }
        self.row.pop("proposals")
        self.row["composition"] = {"alternatives": [trial]}
        self.info.update(
            edit={"draft": "lr-005"},
            existing_rule=True,
            print_veto=False,
            free_type="stable",
        )
        return trial

    def test_recovered_part_can_only_support_a_local_edit(self):
        self.component()
        review = Review(*self.packets())
        [candidate] = review.candidates()
        draft = review.draft(self.figure, self.tile)
        self.assertEqual(candidate["edit"], draft["edit"])
        self.assertEqual(draft["edit"]["witness"], self.after)
        self.assertEqual(draft["studio"]["kage"], self.after + "$" + self.ref)
        self.assertEqual(draft["studio"]["deps"], {"tiny@3": self.after})
        for key, val in (
            ("existing_rule", False),
            ("print_veto", True),
            ("free_type", "sensitive"),
            ("edit", {"draft": "lr-003"}),
        ):
            old = self.info[key]
            self.info[key] = val
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.draft()
            self.info[key] = old

    def test_component_prints_do_not_authorize_other_changes(self):
        trial = self.component()
        patch = trial["graft"]
        for replacement in (
            {"kind": "part_copy"},
            {"kind": "part_reference"},
            {"witness": [0]},
            {"remove": [0, 1]},
            {"remove": [1]},
            {"kind": "role"},
            {"witness": [2]},
            {"kage": patch["kage"].replace("tiny@3", "tiny")},
        ):
            trial["graft"] = {**patch, **replacement}
            with self.subTest(change=replacement), self.assertRaises(ValueError):
                self.draft()
        trial["graft"] = dict(patch, kind="stroke")
        self.assertEqual(self.draft()["edit"]["kind"], "stroke")
        trial["passes_existing_rule"] = False
        with self.assertRaisesRegex(ValueError, "eligible"):
            self.draft()
        trial["passes_existing_rule"] = True
        trial["spacing"]["kage"] = self.before + "$" + self.before
        with self.assertRaisesRegex(ValueError, "witness"):
            self.draft()

    def test_no_hidden_edits(self):
        for change in (
            {"entry": -1},
            {"shift": [1, -1]},
            {"shift": [0, -2], "after": self.after[:-3] + "148"},
            {"shift": [0, -0.25], "after": self.after[:-3] + "149.75"},
            {"after": self.after.replace("1:12", "1:0")},
            {"shift": [1, 0], "after": self.before.replace(":49.5:150", ":50.5:150")},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replay(self.raw, {**self.edit, **change})

    def test_only_a_matching_recurring_junction_is_accepted(self):
        self.info.update(stable=[["gothic", "junction"]], joins={"gothic/4/4/6/4": 12})
        self.proof["improvements"] = ["gothic/ttf", "gothic/cff"]
        self.assertEqual(self.draft()["studio"]["style"], "gothic")
        self.proof["improvements"].pop()
        with self.assertRaisesRegex(ValueError, "export"):
            self.draft()


if __name__ == "__main__":
    unittest.main()
