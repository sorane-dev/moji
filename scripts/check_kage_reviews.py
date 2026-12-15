"""Regression tests for public KAGE selection and the human review handoff."""
import hashlib
import json
import sqlite3
import unittest
from uuid import uuid4

from kage_reviews import CATALOG, brief, ingest


class Reviews(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.record = dict(id="GJ000557", seq=1, event_id=str(uuid4()), kage="1:0:0:1:1:2:2",
                           reviewed_at="2026-12-13T10:30:00Z", reviewer_status="needs_review",
                           catalog_version="older", note="点を確認\n# heading")

    def test_latest_and_history(self):
        approved = dict(self.record, seq=2, event_id=str(uuid4()), reviewer_status="approved")
        data = [json.dumps(approved), json.dumps(self.record)]
        self.assertEqual(ingest(self.db, data), 2)
        self.assertEqual(ingest(self.db, data), 0)
        self.assertEqual(self.db.execute("SELECT verdict FROM kage_latest").fetchall(), [("approved",)])
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        text = brief(self.db, catalog)
        self.assertIn('"matches_current_catalog": false', text)
        self.assertNotIn("\n# heading", text)
        self.assertNotIn(self.record["id"], brief(self.db, catalog, pending_only=True))

    def test_conflicting_or_invalid_events_do_not_partially_import(self):
        for bad in (dict(self.record, note="other"), dict(self.record, event_id=str(uuid4()), reviewer_status="high_confidence")):
            with self.assertRaises(ValueError):
                ingest(self.db, [json.dumps(self.record), json.dumps(bad)])
            self.assertEqual(self.db.execute("SELECT count(*) FROM kage_reviews").fetchone()[0], 0)

    def test_public_catalog_and_initial_sample_agree(self):
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        sample = json.loads(CATALOG.with_name("gj-showcase.json").read_text(encoding="utf-8"))
        self.assertEqual(sample["generated_phase"], catalog["generated_phase"])
        items = {i["figure_name"]: i for i in catalog["items"]}
        self.assertEqual(len(items), len(catalog["items"]))
        self.assertEqual(len(items), catalog["total_missing_gj"])
        self.assertEqual(len(sample["items"]), 100)
        for row in sample["items"]:
            for field in ("kage", "quality", "reviewer_status", "source_reference"):
                self.assertEqual(row[field], items[row["figure_name"]][field])
            self.assertEqual(row["candidates"][0]["kage"], row["kage"])
        for pack in (catalog, sample):
            for row in pack["items"]:
                if row["reviewer_status"] == "high_confidence":
                    self.assertFalse(any(row["quality"]["topology"].values()))
                for definition in [row, *row["candidates"]]:
                    self.check_dependencies(pack["dependencies"], definition["kage"], set())

    def test_render_snapshot_matches_definitions(self):
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        sample = json.loads(CATALOG.with_name("gj-showcase.json").read_text(encoding="utf-8"))
        self.assertEqual(sample["render_snapshot"], catalog["render_snapshot"])
        for row in catalog["items"]:
            fit = row["render_fit"]
            if not fit["applies_to_item"]:
                self.assertIn(fit, (
                    {"source": "glyphwiki", "applies_to_item": False},
                    {"source": "catalog_updated", "applies_to_item": False},
                ))
                continue
            self.assertEqual(fit["sha256"], hashlib.sha256(row["kage"].encode()).hexdigest())
            self.assertEqual(fit["url"], catalog["render_snapshot"]["path"] + "?q=" + row["figure_name"])
            self.assertLessEqual(0, fit["standard_iou"])
            self.assertLessEqual(fit["standard_iou"], fit["selected_iou"])
            self.assertLessEqual(fit["selected_iou"], 1)

    def check_dependencies(self, deps, raw, path):
        for entry in raw.split("$"):
            if entry.startswith("99:"):
                key = entry.split(":")[7]
                self.assertNotIn(key, path)
                self.check_dependencies(deps, deps[key], path | {key})


if __name__ == "__main__":
    unittest.main()
