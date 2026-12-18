#!/usr/bin/env python3
"""Unit and WASM parity tests for scripts/gj_visual_repair.py and eval_gj_wasm.mjs."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import unittest
import zlib

from scripts import gj_visual_repair as vr


REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_rgba_png(w: int, h: int, ink: list[int], rgb: tuple[int, int, int] = (26, 35, 32)) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    stride = w * 4
    raw = bytearray((stride + 1) * h)
    for y in range(h):
        off = y * (stride + 1)
        raw[off] = 0
        for x in range(w):
            a = ink[y * w + x]
            dst = off + 1 + x * 4
            raw[dst : dst + 4] = bytes((rgb[0], rgb[1], rgb[2], a))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")


def _draw_box(buf: bytearray, size: int, x0: int, y0: int, x1: int, y1: int, thick: int = 4) -> None:
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if x < x0 + thick or x > x1 - thick or y < y0 + thick or y > y1 - thick:
                buf[y * size + x] = 255


class TestGjVisualRepair(unittest.TestCase):
    def test_mask_analysis_counters_and_blobs(self) -> None:
        tile = 64
        ref = bytearray(tile * tile)
        _draw_box(ref, tile, 10, 10, 40, 40, thick=4)

        png_bytes = _make_rgba_png(tile, tile, list(ref))
        w, h, decoded = vr.read_png_gray_bytes(png_bytes, alpha_mask=True)
        self.assertEqual((w, h), (tile, tile))
        self.assertEqual(decoded, ref)

        # Open top bar partially -> ref counter opens; also create a second spurious counter + extra blob.
        cand = bytearray(ref)
        for y in range(10, 14):
            for x in range(22, 29):
                cand[y * tile + x] = 0
        _draw_box(cand, tile, 44, 44, 58, 58, thick=3)

        got = bytearray(ref)
        for y in range(14, 37):
            for x in range(14, 37):
                got[y * tile + x] = 255  # Gothic counter collapsed to zero

        res = vr.analyze_masks(ref, cand, got, tile=tile)
        self.assertEqual(res["ref_counters"], 1)
        self.assertEqual(res["mincho_counters"], 1)
        self.assertEqual(len(res["opened_counter_boxes"]), 1)
        self.assertEqual(len(res["new_counter_boxes"]), 1)
        self.assertGreater(len(res["missing_blobs"]), 0)
        self.assertGreater(len(res["extra_blobs"]), 0)
        self.assertTrue(res["gothic_zero_ctr"])

    def test_acceptance_gate_rules(self) -> None:
        base_q = {
            "status": "NeedsReview",
            "iou": 0.88,
            "max_missing_blob": 28,
            "max_extra_blob": 10,
            "topology": {"missing_marks": 0, "opened_counters": 1, "new_counters": 0},
        }
        hc_q = {
            "status": "HighConfidence",
            "iou": 0.875,
            "max_missing_blob": 8,
            "max_extra_blob": 8,
            "topology": {"missing_marks": 0, "opened_counters": 0, "new_counters": 0},
        }
        b_an = {"ref_counters": 2, "gothic_counters": 2, "gothic_zero_ctr": False, "gothic_ink": 0.25}
        a_an_ok = {"ref_counters": 2, "gothic_counters": 2, "gothic_zero_ctr": False, "gothic_ink": 0.26}

        passed, reasons = vr.check_patch_acceptance(
            before_q=base_q, after_q=hc_q, before_analysis=b_an, after_analysis=a_an_ok, gothic_ok=True
        )
        self.assertTrue(passed, reasons)

        # Reject Gothic zero_ctr regression
        a_an_zero = {"ref_counters": 2, "gothic_counters": 0, "gothic_zero_ctr": True, "gothic_ink": 0.26}
        passed, reasons = vr.check_patch_acceptance(
            before_q=base_q, after_q=hc_q, before_analysis=b_an, after_analysis=a_an_zero, gothic_ok=True
        )
        self.assertFalse(passed)
        self.assertIn("gothic_zero_ctr_introduced", reasons)

        # Reject topology category regression
        reg_q = {
            "status": "NeedsReview",
            "iou": 0.90,
            "max_missing_blob": 10,
            "max_extra_blob": 10,
            "topology": {"missing_marks": 0, "opened_counters": 0, "new_counters": 1},
        }
        passed, reasons = vr.check_patch_acceptance(
            before_q=base_q, after_q=reg_q, before_analysis=b_an, after_analysis=a_an_ok, gothic_ok=True
        )
        self.assertFalse(passed)
        self.assertTrue(any(r.startswith("topology_regressed:new_counters") for r in reasons))

    def test_eval_rejects_base_kage_sha256_mismatch(self) -> None:
        cat_path = REPO_ROOT / "crates/moji-kage-editor/public/gj-catalog.json"
        tmp_patch = Path("/tmp/moji-eval/test_bad_sha_patch.json")
        tmp_patch.parent.mkdir(parents=True, exist_ok=True)
        tmp_patch.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "patches": [
                        {
                            "figure_name": "GJ006577",
                            "base_kage_sha256": "0" * 64,
                            "after_kage": "1:0:0:10:10:100:10",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        all_passed, rows = vr.evaluate_patches(cat_path, tmp_patch)
        self.assertFalse(all_passed)
        self.assertTrue(rows[0]["reasons"][0].startswith("base_kage_sha256_mismatch"))

    def test_live_wasm_smoke_gj006577(self) -> None:
        cat_path = REPO_ROOT / "crates/moji-kage-editor/public/gj-catalog.json"
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        item = next(it for it in cat["items"] if it["figure_name"] == "GJ006577")
        res = vr.invoke_eval_wasm(
            cat_path,
            [{"figure_name": "GJ006577", "kage": item["kage"]}],
            include_images=True,
        )
        self.assertEqual(len(res), 1)
        ev = res[0]
        self.assertTrue(ev["ok"], ev)
        self.assertTrue(ev["gothic_ok"], ev)
        self.assertAlmostEqual(ev["after"]["iou"], item["quality"]["iou"], places=6)
        self.assertEqual(ev["after"]["topology"], item["quality"]["topology"])
        _, _, got_ink = vr.decode_data_url_png(ev["images"]["gothic_after"])
        self.assertGreater(sum(1 for v in got_ink if v >= vr.INK_THRESHOLD), 100)

    def test_downsample_and_64px_blobs(self) -> None:
        ref = bytearray(128 * 128)
        cand = bytearray(128 * 128)
        # 2x2 rounding edge check: sum = 406 -> (406 + 2) // 4 == 102 (>= INK_THRESHOLD)
        cand[0] = 200
        cand[1] = 206
        down = vr.downsample_128_to_64(cand)
        self.assertEqual(len(down), 64 * 64)
        self.assertEqual(down[0], 102)

        # Draw a 10x8 solid block in 128px (=> 5x4 = 20px missing blob at 64px)
        for y in range(20, 28):
            for x in range(40, 50):
                ref[y * 128 + x] = 255
        # Draw an 8x8 block in cand (=> 4x4 = 16px extra blob at 64px)
        for y in range(80, 88):
            for x in range(80, 88):
                cand[y * 128 + x] = 255

        m_blobs = vr.find_diff_blobs_64(ref, cand, extra=False, min_area=10)
        e_blobs = vr.find_diff_blobs_64(ref, cand, extra=True, min_area=10)
        self.assertEqual(len(m_blobs), 1)
        self.assertEqual(m_blobs[0]["area"], 20)
        self.assertEqual(m_blobs[0]["bbox_px"], [20, 10, 24, 13])
        self.assertEqual(len(e_blobs), 1)
        self.assertEqual(e_blobs[0]["area"], 16)
        self.assertEqual(e_blobs[0]["bbox_px"], [40, 40, 43, 43])

    def test_live_wasm_no_gothic_flag(self) -> None:
        cat_path = REPO_ROOT / "crates/moji-kage-editor/public/gj-catalog.json"
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        item = next(it for it in cat["items"] if it["figure_name"] == "GJ006577")
        res = vr.invoke_eval_wasm(
            cat_path,
            [{"figure_name": "GJ006577", "kage": item["kage"]}],
            include_images=True,
            run_gothic=False,
        )
        self.assertEqual(len(res), 1)
        ev = res[0]
        self.assertTrue(ev["ok"], ev)
        self.assertTrue(ev["gothic_ok"])
        self.assertIsNone(ev["gothic_changed"])
        self.assertIn("after", ev["images"])
        self.assertNotIn("gothic_after", ev["images"])

    def test_native_eval_batch_matches_wasm_gj006577(self) -> None:
        cat_path = REPO_ROOT / "crates/moji-kage-editor/public/gj-catalog.json"
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        item = next(it for it in cat["items"] if it["figure_name"] == "GJ006577")
        payload = [{"figure_name": "GJ006577", "kage": item["kage"]}]

        wasm_ev = vr.invoke_eval_wasm(cat_path, payload, include_images=True, run_gothic=False)[0]
        native_ev = vr.invoke_eval_native(cat_path, payload, include_images=True)[0]

        self.assertTrue(wasm_ev["ok"], wasm_ev)
        self.assertTrue(native_ev["ok"], native_ev)
        wq = wasm_ev["after"]
        nq = native_ev["after"]
        self.assertAlmostEqual(nq["iou"], wq["iou"], places=6)
        self.assertEqual(nq["max_missing_blob"], wq["max_missing_blob"])
        self.assertEqual(nq["max_extra_blob"], wq["max_extra_blob"])
        self.assertEqual(nq["topology"], wq["topology"])
        self.assertEqual(nq["status"], wq["status"])

        _, _, w_ref = vr.decode_data_url_png(wasm_ev["images"]["reference"])
        _, _, n_ref = vr.decode_data_url_png(native_ev["images"]["reference"])
        _, _, w_after = vr.decode_data_url_png(wasm_ev["images"]["after"])
        _, _, n_after = vr.decode_data_url_png(native_ev["images"]["after"])
        self.assertEqual(n_ref, w_ref)
        self.assertEqual(n_after, w_after)

    def test_apply_syncs_showcase(self) -> None:
        import tempfile

        cat_src = REPO_ROOT / "crates/moji-kage-editor/public/gj-catalog.json"
        show_src = REPO_ROOT / "crates/moji-kage-editor/public/gj-showcase.json"
        cat_orig = json.loads(cat_src.read_text(encoding="utf-8"))
        show_orig = json.loads(show_src.read_text(encoding="utf-8"))
        show_row = show_orig["items"][0]
        target_fn = show_row["figure_name"]
        good_kage = show_row["kage"]

        # Drop the first two strokes in temp fixtures so restoring good_kage triggers NeedsReview -> HighConfidence.
        segs = [s for s in good_kage.split("$") if s.strip()]
        bad_kage = "$".join(segs[2:])

        for it in cat_orig["items"]:
            if it["figure_name"] == target_fn:
                it["kage"] = bad_kage
                break
        show_row["kage"] = bad_kage
        if show_row.get("candidates"):
            show_row["candidates"][0]["kage"] = bad_kage

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            tmp_cat = tmp_dir / "cat.json"
            tmp_show = tmp_dir / "show.json"
            tmp_patch = tmp_dir / "patch.json"
            out_cat = tmp_dir / "out_cat.json"
            tmp_cat.write_text(json.dumps(cat_orig), encoding="utf-8")
            tmp_show.write_text(json.dumps(show_orig), encoding="utf-8")
            tmp_patch.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "patches": [
                            {
                                "figure_name": target_fn,
                                "base_kage_sha256": vr.kage_sha256(bad_kage),
                                "after_kage": good_kage,
                                "dependencies": {},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            rc = vr.main(
                [
                    "apply",
                    "--catalog",
                    str(tmp_cat),
                    "--patches",
                    str(tmp_patch),
                    "--out",
                    str(out_cat),
                    "--showcase",
                    str(tmp_show),
                    "--phase",
                    "GJ-TEST-SYNC",
                ]
            )
            self.assertEqual(rc, 0)
            new_cat = json.loads(out_cat.read_text(encoding="utf-8"))
            new_show = json.loads(tmp_show.read_text(encoding="utf-8"))
            self.assertEqual(new_cat["generated_phase"], "GJ-TEST-SYNC")
            self.assertEqual(new_show["generated_phase"], "GJ-TEST-SYNC")
            cat_row = next(it for it in new_cat["items"] if it["figure_name"] == target_fn)
            synced_row = next(it for it in new_show["items"] if it["figure_name"] == target_fn)
            self.assertEqual(synced_row["kage"], good_kage)
            self.assertEqual(synced_row["kage"], cat_row["kage"])
            self.assertEqual(synced_row["quality"], cat_row["quality"])
            self.assertEqual(synced_row["candidates"][0]["kage"], cat_row["kage"])
            self.assertEqual(synced_row["candidates"][0]["quality"], cat_row["quality"])

    def test_expand_single_component_inline_preserves_wasm_score(self) -> None:
        cat_path = REPO_ROOT / "crates/moji-kage-editor/public/gj-catalog.json"
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        deps = cat["dependencies"]
        chosen: tuple[dict, dict, str] | None = None
        for it in cat["items"]:
            for e in vr.parse_kage_entries(it["kage"]):
                if e["kind"] != "component":
                    continue
                exp = vr.expand_single_component_inline(it["kage"], e["idx"], deps)
                if exp is not None:
                    chosen = (it, e, exp)
                    break
            if chosen is not None:
                break

        self.assertIsNotNone(chosen)
        assert chosen is not None
        item, comp_entry, expanded_kage = chosen
        fn = item["figure_name"]
        comp_name = comp_entry["raw"].split(":")[7]
        self.assertTrue(comp_name)
        before_comp_count = sum(1 for e in vr.parse_kage_entries(item["kage"]) if e["kind"] == "component")
        after_comp_count = sum(1 for e in vr.parse_kage_entries(expanded_kage) if e["kind"] == "component")
        self.assertLess(after_comp_count, before_comp_count)

        res = vr._eval_batches(
            cat_path,
            [
                {"figure_name": fn, "kage": item["kage"]},
                {"figure_name": fn, "kage": expanded_kage},
            ],
            batch_size=10,
            include_images=False,
            run_gothic=False,
        )
        orig_q = res[0]["after"]
        exp_q = res[1]["after"]
        self.assertEqual(exp_q["topology"], orig_q["topology"])
        self.assertLessEqual(abs(float(exp_q["iou"]) - float(orig_q["iou"])), 1e-4)

    def test_generate_entry_candidates_allow_drop(self) -> None:
        kage = "$".join(
            [
                "99:0:0:10:10:90:90:comp_a",
                "1:0:2:20:40:180:40",
                "1:22:7:100:20:100:180",
                "1:0:2:40:140:160:140",
            ]
        )
        entries = vr.parse_kage_entries(kage)
        comp_entry = entries[0]
        stroke_entry = entries[1]

        no_drop = vr._generate_entry_candidates(kage, stroke_entry, allow_drop=False)
        self.assertFalse(any(desc.endswith(" drop") for desc, _ in no_drop))

        with_drop = vr._generate_entry_candidates(kage, stroke_entry, allow_drop=True)
        drops = [(desc, nk) for desc, nk in with_drop if desc == "[1] drop"]
        self.assertEqual(len(drops), 1)
        self.assertEqual(
            drops[0][1],
            "99:0:0:10:10:90:90:comp_a$1:22:7:100:20:100:180$1:0:2:40:140:160:140",
        )

        comp_drop = vr._generate_entry_candidates(kage, comp_entry, allow_drop=True)
        self.assertFalse(any(desc.endswith(" drop") for desc, _ in comp_drop))


if __name__ == "__main__":
    unittest.main()
