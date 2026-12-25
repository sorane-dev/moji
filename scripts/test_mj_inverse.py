"""Exercise the replay checks without font inputs, model weights or a GPU."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

LAB = Path(__file__).resolve().parent / "glyph_lab"
sys.path.insert(0, str(LAB))
import replay_inverse as replay
import score_inverse as scores


class InverseTests(unittest.TestCase):
    def test_split_distinguishes_parent_and_radical_leakage(self):
        doc = {
            "views": replay.VIEWS,
            "splits": {
                part: [
                    {
                        "id": i,
                        "codepoint": i,
                        "source": str(i),
                        "kage": str(i),
                        "radical": 7,
                    }
                ]
                for i, part in enumerate(replay.COUNTS)
            },
        }
        small = {key: 1 for key in replay.COUNTS}
        with TemporaryDirectory() as tmp, patch.object(replay, "COUNTS", small):
            path = Path(tmp) / "split.json"
            path.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "overlapping radical"):
                replay.check_split(path, "radical")
            # Parent splits permit shared radicals but still require pinned IDs.
            with self.assertRaisesRegex(ValueError, "changed examples"):
                replay.check_split(path, "parent")
            doc["splits"]["test"][0]["kage"] = doc["splits"]["train"][0]["kage"]
            path.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "overlapping kage"):
                replay.check_split(path, "parent")

    def test_row_identity_and_averages(self):
        cases = [{"id": "a"}, {"id": "b"}]
        report = {
            "rows": [
                {
                    "id": "b",
                    "p0": 2,
                    "teacher_iou": 0.9,
                    "input_iou": 0.8,
                    "expected_strokes": 2,
                    "predicted_strokes": 1,
                },
                {
                    "id": "a",
                    "p0": 0,
                    "teacher_iou": 0.6,
                    "input_iou": 0.7,
                    "expected_strokes": 3,
                    "predicted_strokes": 3,
                },
            ],
            "p0_rate": 0.5,
            "teacher_iou": 0.75,
            "input_iou": 0.75,
            "stroke_count_accuracy": 0.5,
        }
        result = scores.summarize(report, cases)
        self.assertEqual(result["p0_glyphs"], 1)
        self.assertEqual(result["iou_ge_0_6_without_p0"], 1)
        with self.assertRaisesRegex(ValueError, "averages"):
            scores.summarize(dict(report, p0_rate=0), cases)
        report["rows"][0]["id"] = "a"
        with self.assertRaisesRegex(ValueError, "MJ ID"):
            scores.summarize(report, cases)

    def test_paired_radicals_keep_the_same_glyphs(self):
        cases = [{"id": 1, "radical": 7}, {"id": 2, "radical": 7}]
        result = scores.paired(cases, {1: 0.7, 2: 0.2}, {2: 0.3, 1: 0.6})
        self.assertEqual(result["mean_difference"], 0)
        self.assertEqual(result["radical_cluster_interval_95"], [0, 0])

    def test_locked_summary_covers_both_splits_and_every_view(self):
        sample = json.loads((LAB / "samples/inverse-v1.json").read_text())
        for mode, (_, digest) in replay.SPLITS.items():
            self.assertEqual(sample[mode]["split_sha256"], digest)
            for partition in ("validation", "test"):
                result = sample[mode][partition]
                self.assertEqual(result["glyphs"], 96)
                self.assertRegex(result["predictions_sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(set(result["models"]), set(scores.MODELS[mode]))
                for views in result["models"].values():
                    self.assertEqual(set(views), set(replay.VIEWS))
                    for view in views.values():
                        self.assertAlmostEqual(
                            view["p0_rate"], view["p0_glyphs"] / 96, places=6
                        )
        evaluation = sample["radical"]["test"]["models"]
        self.assertEqual(evaluation["spatial-render"]["ipamj"]["p0_glyphs"], 25)
        self.assertEqual(evaluation["spatial-joints"]["ipamj"]["p0_glyphs"], 19)
        self.assertEqual(
            evaluation["spatial-program"]["ipamj"]["in_vocabulary_refs"], 1
        )
        self.assertEqual(
            sample["parent"]["test"]["models"]["spatial-program"]["ipamj"][
                "matched_refs"
            ],
            26,
        )


if __name__ == "__main__":
    unittest.main()
