#!/usr/bin/env python3
"""Unit tests for scripts/triage_gj_review.py."""

from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import triage_gj_review as tgr  # noqa: E402


def _make_item(
    fig: str,
    status: str = "needs_review",
    iou: float = 0.88,
    chamfer: float = 0.14,
    miss: int = 10,
    extra: int = 10,
    opened: int = 0,
    new_cnt: int = 0,
    breaks: int = 0,
    strategy: str = "whole_glyph_edit",
    source_ref: str = "medial_axis+optimize",
    kage: str = "1:0:0:20:20:180:20$99:0:0:20:30:180:180:part-a",
) -> dict:
    return {
        "figure_name": fig,
        "glyphwiki_name": fig.lower().replace("gj", "jgj-"),
        "provisional_codepoint_hex": "U+100001",
        "reviewer_status": status,
        "strategy": strategy,
        "source_reference": source_ref,
        "kage": kage,
        "quality": {
            "iou": iou,
            "chamfer_kage": chamfer,
            "max_missing_blob": miss,
            "max_extra_blob": extra,
            "tiny_stroke_count": 0,
            "stroke_count": 12,
            "topology": {
                "missing_marks": 0,
                "opened_counters": opened,
                "new_counters": new_cnt,
            },
            "connectivity": {"breaks": breaks, "joins": 0},
        },
    }


class TestTriageGjReview(unittest.TestCase):
    def test_tier_classification_and_baseline_delta(self) -> None:
        p0_low = _make_item("GJ000001", iou=0.75)
        p0_topo = _make_item("GJ000002", iou=0.84, new_cnt=1)
        p1_skel = _make_item("GJ000003", iou=0.87, strategy="skeleton_trace")
        p1_blob = _make_item("GJ000004", iou=0.88, miss=30)
        p2_border = _make_item("GJ000005", iou=0.92, extra=24)
        hc_ok = _make_item("GJ000006", status="high_confidence", iou=0.91)
        baseline = {
            "generated_phase": "BEFORE",
            "items": [
                p0_low,
                p0_topo,
                p1_skel,
                p1_blob,
                p2_border,
                _make_item("GJ000006", status="needs_review", iou=0.88, extra=25, source_ref="old+mincho-v5-review"),
            ],
            "dependencies": {"part-a": "1:0:0:20:40:180:40"},
        }
        after = {
            "generated_phase": "AFTER",
            "items": [
                p0_low,
                p0_topo,
                p1_skel,
                p1_blob,
                p2_border,
                _make_item(
                    "GJ000006",
                    status="high_confidence",
                    iou=0.91,
                    extra=12,
                    source_ref="old+mincho-v5-review+refine",
                    kage="1:0:0:25:25:175:25",
                ),
            ],
            "dependencies": {"part-a": "1:0:0:20:40:180:40"},
        }

        summary = tgr.summarize_catalog(after, baseline=baseline)
        self.assertEqual(summary["tier_counts"], {"P0_structural": 2, "P1_major": 2, "P2_borderline": 1})
        self.assertEqual([r["figure_name"] for r in summary["queue"]], ["GJ000002", "GJ000001", "GJ000003", "GJ000004", "GJ000005"])
        delta = summary["baseline"]["delta"]
        self.assertEqual(delta["high_confidence"], 1)
        self.assertEqual(delta["needs_review"], -1)
        self.assertEqual(delta["changed_kage_count"], 1)
        self.assertEqual(delta["promoted_to_hc_count"], 1)
        self.assertEqual(delta["mincho_v5_review_changed"], ["GJ000006"])

    def test_cli_generates_summary_and_valid_png_sheets(self) -> None:
        cat = {
            "generated_phase": "TEST-1",
            "items": [
                _make_item("GJ000001", iou=0.75, opened=1),
                _make_item("GJ000002", iou=0.86, extra=36),
                _make_item("GJ000003", status="high_confidence", iou=0.92),
            ],
            "dependencies": {"part-a": "1:0:0:20:40:180:40"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            cat_path = t / "gj-catalog.json"
            cat_path.write_text(json.dumps(cat), encoding="utf-8")
            out_dir = t / "out"
            res = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve().parent / "triage_gj_review.py"),
                    "--catalog",
                    str(cat_path),
                    "--out-dir",
                    str(out_dir),
                    "--moji-kage",
                    str(t / "nonexistent-moji-kage"),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            summary = json.loads((out_dir / "triage-summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["tier_counts"], {"P0_structural": 1, "P1_major": 1, "P2_borderline": 0})
            for name in ("contact-p0.png", "contact-p1-top.png"):
                data = (out_dir / name).read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                w, h = struct.unpack_from(">II", data, 16)
                self.assertGreater(w, 200)
                self.assertGreater(h, 100)


if __name__ == "__main__":
    unittest.main()
