#!/usr/bin/env python3
"""Unit tests for scripts/package_bunsen_release.py."""

import hashlib
import io
import json
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_bunsen_release as pkg  # noqa: E402


class PackageBunsenReleaseTests(unittest.TestCase):
    def test_packages_six_archives_manifests_licenses_and_checksums(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            orig = root / "originals"
            stage = root / "stage"
            out = root / "release"

            repo.mkdir()
            (repo / "OFL.txt").write_text("SIL OPEN FONT LICENSE Version 1.1\n", encoding="utf-8")
            (repo / "LICENSE").write_text("MIT OR Apache-2.0\n", encoding="utf-8")
            (repo / "LICENSE-MIT").write_text("MIT LICENSE TEXT\n", encoding="utf-8")
            (repo / "LICENSE-APACHE").write_text("APACHE 2.0 TEXT\n", encoding="utf-8")

            gw_dir = orig / "glyphwiki"
            gw_dir.mkdir(parents=True)
            gw_tar = gw_dir / "dump.tar.gz"
            with tarfile.open(gw_tar, "w:gz") as tf:
                lic_data = b"Copyright 2009 GlyphWiki Project.\n"
                ti = tarfile.TarInfo("LICENSE.txt")
                ti.size = len(lic_data)
                tf.addfile(ti, io.BytesIO(lic_data))

            ulic_dir = orig / "unicode-license"
            ulic_dir.mkdir(parents=True)
            (ulic_dir / "license.txt").write_text("UNICODE LICENSE V3 TEXT\n", encoding="utf-8")

            cov_sample = {
                "unicode_cjk_ideographs_total": 102999,
                "unicode_cjk_ideographs_covered": 102999,
                "unicode_aux_total": 787,
                "unicode_aux_covered": 787,
                "svs_total": 1002,
                "svs_covered": 1002,
                "ivd_total": 29642,
                "ivd_covered": 29642,
                "mj_glyphs": 65299,
                "mj_uvs_zero_gid_reused": 14371,
                "mj_uvs_new_glyphs": 4513,
                "gj_pup_glyphs": 9421,
                "ex_scalar_glyphs": 50828,
                "ex_uvs_new_glyphs": 162,
            }

            expected_fonts = {
                "mincho-pancjk/BunsenMincho-PanCJK.otc": b"ttcf-mincho-static",
                "gothic-pancjk/BunsenGothic-PanCJK.otc": b"ttcf-gothic-static",
                "mincho-pancjk-vf/BunsenMincho-PanCJK-VF.otc": b"ttcf-mincho-vf",
                "gothic-pancjk-vf/BunsenGothic-PanCJK-VF.otc": b"ttcf-gothic-vf",
                "mincho-pancjk/BunsenMincho-MJ.woff2": b"wOF2-mmj",
                "mincho-pancjk/BunsenMincho-GJ.woff2": b"wOF2-mgj",
                "mincho-pancjk/BunsenMincho-EX.woff2": b"wOF2-mex",
                "mincho-pancjk-vf/BunsenMincho-MJ-VF.woff2": b"wOF2-mmjv",
                "mincho-pancjk-vf/BunsenMincho-GJ-VF.woff2": b"wOF2-mgjv",
                "mincho-pancjk-vf/BunsenMincho-EX-VF.woff2": b"wOF2-mexv",
                "gothic-pancjk/BunsenGothic-MJ.woff2": b"wOF2-gmj",
                "gothic-pancjk/BunsenGothic-GJ.woff2": b"wOF2-ggj",
                "gothic-pancjk/BunsenGothic-EX.woff2": b"wOF2-gex",
                "gothic-pancjk-vf/BunsenGothic-MJ-VF.woff2": b"wOF2-gmjv",
                "gothic-pancjk-vf/BunsenGothic-GJ-VF.woff2": b"wOF2-ggjv",
                "gothic-pancjk-vf/BunsenGothic-EX-VF.woff2": b"wOF2-gexv",
            }
            for rel, blob in expected_fonts.items():
                p = stage / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(blob)

            (stage / "mincho-pancjk" / "manifest-pancjk.json").write_text(
                json.dumps({"pancjk_coverage": cov_sample}), encoding="utf-8"
            )
            (stage / "gothic-pancjk" / "manifest-pancjk.json").write_text(
                json.dumps({"pancjk_coverage": cov_sample}), encoding="utf-8"
            )
            for vf_sub in ("mincho-pancjk-vf", "gothic-pancjk-vf"):
                for face in ("mj", "gj", "ex"):
                    (stage / vf_sub / f"manifest-pancjk-{face}-vf.json").write_text(
                        json.dumps({"face": face}), encoding="utf-8"
                    )

            manifest = pkg.build_release(
                version="bunsen-v0.1.0",
                stage_dir=stage,
                originals_dir=orig,
                out_dir=out,
                repo_root=repo,
                commit="7c80f5d000000000000000000000000000000000",
            )

            self.assertEqual(manifest["tag"], "bunsen-v0.1.0")
            self.assertEqual(manifest["short_version"], "v0.1.0")
            self.assertEqual(len(manifest["archives"]), 6)
            self.assertEqual(len(manifest["fonts"]), 16)

            for a in manifest["archives"]:
                zp = out / a["filename"]
                self.assertTrue(zp.is_file(), f"missing {zp}")
                with zipfile.ZipFile(zp, "r") as zf:
                    self.assertIsNone(zf.testzip())
                    names = set(zf.namelist())
                    stem = zp.stem
                    for req in (
                        f"{stem}/LICENSE",
                        f"{stem}/NOTICE.txt",
                        f"{stem}/OFL.txt",
                        f"{stem}/README.txt",
                        f"{stem}/LICENSES/LICENSE-MIT",
                        f"{stem}/LICENSES/LICENSE-APACHE",
                        f"{stem}/LICENSES/GLYPHWIKI-LICENSE.txt",
                        f"{stem}/LICENSES/UNICODE-LICENSE-V3.txt",
                    ):
                        self.assertIn(req, names)
                    self.assertIn(b"SIL OPEN FONT LICENSE Version 1.1", zf.read(f"{stem}/OFL.txt"))
                    self.assertIn(
                        b"SIL Open Font License, Version 1.1 (no Reserved Font Name)",
                        zf.read(f"{stem}/NOTICE.txt"),
                    )
                    self.assertIn(b"Copyright 2009 GlyphWiki Project", zf.read(f"{stem}/LICENSES/GLYPHWIKI-LICENSE.txt"))
                    self.assertIn(b"UNICODE LICENSE V3 TEXT", zf.read(f"{stem}/LICENSES/UNICODE-LICENSE-V3.txt"))
                    if a["kind"] == "woff2-bundle":
                        css_name = f"bunsen-{a['style']}-pancjk.css"
                        self.assertIn(f"{stem}/{css_name}", names)
                        css_txt = zf.read(f"{stem}/{css_name}").decode("utf-8")
                        self.assertIn("font-weight: 300 700;", css_txt)
                        for zi in zf.infolist():
                            if zi.filename.endswith(".woff2"):
                                self.assertEqual(zi.compress_type, zipfile.ZIP_STORED)

            # Verify every font entry sha256 & byte size matches input
            font_by_rel = {f["relative_path"]: f for f in manifest["fonts"]}
            for rel, blob in expected_fonts.items():
                self.assertEqual(font_by_rel[rel]["bytes"], len(blob))
                self.assertEqual(font_by_rel[rel]["sha256"], hashlib.sha256(blob).hexdigest())

            # Verify SHA256SUMS.txt verifies every listed file cleanly
            sums_txt = (out / "SHA256SUMS.txt").read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(sums_txt), 7)
            for line in sums_txt:
                digest, fname = line.split("  ", 1)
                self.assertEqual(
                    digest,
                    hashlib.sha256((out / fname).read_bytes()).hexdigest(),
                )

            notes_txt = (out / "RELEASE-NOTES.md").read_text(encoding="utf-8")
            self.assertIn("102,999 / 102,999", notes_txt)
            self.assertIn("BunsenMincho-PanCJK-VF-OTC-v0.1.0.zip", notes_txt)
            self.assertIn("sha256sum -c SHA256SUMS.txt", notes_txt)
            self.assertNotIn("初回プレリリース", notes_txt)
            self.assertIn("(Pre-release)", notes_txt)

    def test_v020_release_embeds_gj_catalog_and_drops_prerelease_banner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            orig = root / "originals"
            stage = root / "stage"
            out = root / "release"

            repo.mkdir()
            (repo / "OFL.txt").write_text("SIL OPEN FONT LICENSE Version 1.1\n", encoding="utf-8")
            (repo / "LICENSE").write_text("MIT OR Apache-2.0\n", encoding="utf-8")
            (repo / "LICENSE-MIT").write_text("MIT LICENSE TEXT\n", encoding="utf-8")
            (repo / "LICENSE-APACHE").write_text("APACHE 2.0 TEXT\n", encoding="utf-8")

            gj_cat = repo / "crates" / "moji-kage-editor" / "public" / "gj-catalog.json"
            gj_cat.parent.mkdir(parents=True)
            gj_cat.write_text(
                json.dumps(
                    {
                        "generated_phase": "GJ-2026-12-18.3",
                        "items": [
                            {
                                "figure_name": "GJ000001",
                                "reviewer_status": "high_confidence",
                                "quality": {
                                    "iou": 0.9,
                                    "topology": {"missing_marks": 0, "opened_counters": 0, "new_counters": 0},
                                },
                            },
                            {
                                "figure_name": "GJ000002",
                                "reviewer_status": "needs_review",
                                "quality": {
                                    "iou": 0.8,
                                    "topology": {"missing_marks": 0, "opened_counters": 1, "new_counters": 0},
                                },
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            gw_dir = orig / "glyphwiki"
            gw_dir.mkdir(parents=True)
            with tarfile.open(gw_dir / "dump.tar.gz", "w:gz") as tf:
                ti = tarfile.TarInfo("LICENSE.txt")
                lic = b"GlyphWiki"
                ti.size = len(lic)
                tf.addfile(ti, io.BytesIO(lic))
            ulic_dir = orig / "unicode-license"
            ulic_dir.mkdir(parents=True)
            (ulic_dir / "license.txt").write_text("UNICODE\n", encoding="utf-8")

            for rel in (
                "mincho-pancjk/BunsenMincho-PanCJK.otc",
                "gothic-pancjk/BunsenGothic-PanCJK.otc",
                "mincho-pancjk-vf/BunsenMincho-PanCJK-VF.otc",
                "gothic-pancjk-vf/BunsenGothic-PanCJK-VF.otc",
                "mincho-pancjk/BunsenMincho-MJ.woff2",
                "mincho-pancjk/BunsenMincho-GJ.woff2",
                "mincho-pancjk/BunsenMincho-EX.woff2",
                "mincho-pancjk-vf/BunsenMincho-MJ-VF.woff2",
                "mincho-pancjk-vf/BunsenMincho-GJ-VF.woff2",
                "mincho-pancjk-vf/BunsenMincho-EX-VF.woff2",
                "gothic-pancjk/BunsenGothic-MJ.woff2",
                "gothic-pancjk/BunsenGothic-GJ.woff2",
                "gothic-pancjk/BunsenGothic-EX.woff2",
                "gothic-pancjk-vf/BunsenGothic-MJ-VF.woff2",
                "gothic-pancjk-vf/BunsenGothic-GJ-VF.woff2",
                "gothic-pancjk-vf/BunsenGothic-EX-VF.woff2",
            ):
                p = stage / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"stub")
            (stage / "mincho-pancjk" / "manifest-pancjk.json").write_text(
                json.dumps({"pancjk_coverage": {"unicode_cjk_ideographs_covered": 102999}}),
                encoding="utf-8",
            )

            manifest = pkg.build_release(
                version="bunsen-v0.2.0",
                stage_dir=stage,
                originals_dir=orig,
                out_dir=out,
                repo_root=repo,
                commit="abcdef1234567",
                prerelease=False,
            )
            self.assertFalse(manifest["prerelease"])
            self.assertEqual(manifest["ai_gj_catalog"]["phase"], "GJ-2026-12-18.3")
            self.assertEqual(manifest["ai_gj_catalog"]["high_confidence"], 1)
            self.assertEqual(manifest["ai_gj_catalog"]["needs_review"], 1)
            self.assertEqual(manifest["ai_gj_catalog"]["topo_errors"], 1)

            notes_txt = (out / "RELEASE-NOTES.md").read_text(encoding="utf-8")
            self.assertNotIn("初回プレリリース", notes_txt)
            self.assertNotIn("(Pre-release)", notes_txt)
            self.assertIn("GJ-2026-12-18.3", notes_txt)
            self.assertIn("Bunsen Pan-CJK Fonts v0.2.0", notes_txt)

    def test_v020_release_ingests_intrinsic_audit_and_build_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            orig = root / "originals"
            stage = root / "stage"
            out = root / "release"

            repo.mkdir()
            (repo / "OFL.txt").write_text("SIL OPEN FONT LICENSE Version 1.1\n", encoding="utf-8")
            (repo / "LICENSE").write_text("MIT OR Apache-2.0\n", encoding="utf-8")
            (repo / "LICENSE-MIT").write_text("MIT LICENSE TEXT\n", encoding="utf-8")
            (repo / "LICENSE-APACHE").write_text("APACHE 2.0 TEXT\n", encoding="utf-8")

            gw_dir = orig / "glyphwiki"
            gw_dir.mkdir(parents=True)
            with tarfile.open(gw_dir / "dump.tar.gz", "w:gz") as tf:
                ti = tarfile.TarInfo("LICENSE.txt")
                lic = b"GlyphWiki"
                ti.size = len(lic)
                tf.addfile(ti, io.BytesIO(lic))
            ulic_dir = orig / "unicode-license"
            ulic_dir.mkdir(parents=True)
            (ulic_dir / "license.txt").write_text("UNICODE\n", encoding="utf-8")

            for rel in (
                "mincho-pancjk/BunsenMincho-PanCJK.otc",
                "gothic-pancjk/BunsenGothic-PanCJK.otc",
                "mincho-pancjk-vf/BunsenMincho-PanCJK-VF.otc",
                "gothic-pancjk-vf/BunsenGothic-PanCJK-VF.otc",
                "mincho-pancjk/BunsenMincho-MJ.woff2",
                "mincho-pancjk/BunsenMincho-GJ.woff2",
                "mincho-pancjk/BunsenMincho-EX.woff2",
                "mincho-pancjk-vf/BunsenMincho-MJ-VF.woff2",
                "mincho-pancjk-vf/BunsenMincho-GJ-VF.woff2",
                "mincho-pancjk-vf/BunsenMincho-EX-VF.woff2",
                "gothic-pancjk/BunsenGothic-MJ.woff2",
                "gothic-pancjk/BunsenGothic-GJ.woff2",
                "gothic-pancjk/BunsenGothic-EX.woff2",
                "gothic-pancjk-vf/BunsenGothic-MJ-VF.woff2",
                "gothic-pancjk-vf/BunsenGothic-GJ-VF.woff2",
                "gothic-pancjk-vf/BunsenGothic-EX-VF.woff2",
            ):
                p = stage / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"stub")

            (stage / "mincho-pancjk" / "manifest-pancjk.json").write_text(
                json.dumps(
                    {
                        "preset_name": "mincho-v7-bunsen",
                        "parts_profile": "bunsen-aesthetic",
                        "finish_mode": "book",
                        "finish_feet": True,
                        "finish_crossbar": True,
                        "latin_metrics": "proportional",
                        "volumes": [{"version_str": "Version 0.2.0"}],
                        "pancjk_coverage": {"unicode_cjk_ideographs_covered": 102999},
                    }
                ),
                encoding="utf-8",
            )
            (stage / "gothic-pancjk" / "manifest-pancjk.json").write_text(
                json.dumps({"preset_name": "gothic-v4", "parts_profile": "bunsen-aesthetic"}),
                encoding="utf-8",
            )
            (stage / "mincho-pancjk-vf" / "manifest-pancjk-mj-vf.json").write_text(
                json.dumps({"finish_mode": "book", "finish_feet": True, "finish_crossbar": True}),
                encoding="utf-8",
            )

            audit_dir = stage / "intrinsic-audit"
            audit_dir.mkdir(parents=True)
            for name, style in (
                ("mincho-static_mj.json", "mincho"),
                ("mincho-vf_mj.json", "mincho"),
                ("gothic-static_mj.json", "gothic"),
            ):
                (audit_dir / name).write_text(
                    json.dumps(
                        {
                            "schema_version": 1,
                            "mode": "font",
                            "style": style,
                            "target_count": 400,
                            "overall_score": 81.25,
                            "axes": [
                                {"id": "structure", "score": 98.0},
                                {"id": "legibility", "score": 60.5},
                                {"id": "outline_hygiene", "score": 99.9},
                            ],
                            "font_tables": {
                                "version_str": "Version 0.2.0",
                                "font_revision": 0.2,
                                "draw_errors": 0,
                                "hinted_errors": 0,
                            },
                        }
                    ),
                    encoding="utf-8",
                )

            manifest = pkg.build_release(
                version="bunsen-v0.2.0",
                stage_dir=stage,
                originals_dir=orig,
                out_dir=out,
                repo_root=repo,
                commit="abcdef1234567",
                prerelease=False,
            )
            self.assertEqual(manifest["build_config"]["mincho_preset"], "mincho-v7-bunsen")
            self.assertEqual(manifest["build_config"]["parts_profile"], "bunsen-aesthetic")
            self.assertEqual(manifest["build_config"]["version_str"], "Version 0.2.0")
            self.assertEqual(len(manifest["intrinsic_audit"]), 3)

            with zipfile.ZipFile(out / "BunsenMincho-PanCJK-OTC-v0.2.0.zip", "r") as zf:
                names = set(zf.namelist())
                self.assertIn(
                    "BunsenMincho-PanCJK-OTC-v0.2.0/manifests/intrinsic-audit/mincho-static_mj.json",
                    names,
                )
                self.assertNotIn(
                    "BunsenMincho-PanCJK-OTC-v0.2.0/manifests/intrinsic-audit/mincho-vf_mj.json",
                    names,
                )
            with zipfile.ZipFile(out / "BunsenMincho-PanCJK-WOFF2-v0.2.0.zip", "r") as zf:
                names = set(zf.namelist())
                self.assertIn(
                    "BunsenMincho-PanCJK-WOFF2-v0.2.0/manifests/intrinsic-audit/mincho-static_mj.json",
                    names,
                )
                self.assertIn(
                    "BunsenMincho-PanCJK-WOFF2-v0.2.0/manifests/intrinsic-audit/mincho-vf_mj.json",
                    names,
                )

            notes_txt = (out / "RELEASE-NOTES.md").read_text(encoding="utf-8")
            self.assertIn("v0.2.0 主な品質・設計改善", notes_txt)
            self.assertIn("7 軸独立品質監査サマリー", notes_txt)
            self.assertIn("mincho-static_mj", notes_txt)
            self.assertIn("81.25", notes_txt)

    def test_v030_release_notes_highlight_v8_v5_and_bunsen_aesthetic(self):
        notes = pkg.render_release_notes(
            version="bunsen-v0.3.0",
            short_ver="v0.3.0",
            commit_sha="1234567890abcdef",
            coverage={},
            archives_meta=[],
            prerelease=False,
            build_meta={
                "mincho_preset": "mincho-v8-bunsen",
                "gothic_preset": "gothic-v5-bunsen",
                "parts_profile": "bunsen-aesthetic",
            },
        )
        self.assertIn("v0.3.0 主な品質・設計改善", notes)
        self.assertIn("mincho-v8-bunsen", notes)
        self.assertIn("gothic-v5-bunsen", notes)
        self.assertIn("vsindex=0/1", notes)
        self.assertIn("PairPosFormat2", notes)
        self.assertIn("ノノカギ", notes)
        self.assertIn("28 ルール / 28 カスタム部首", notes)

    def test_v040_release_notes_highlight_kage_naturalness_and_purification(self):
        notes = pkg.render_release_notes(
            version="bunsen-v0.4.0",
            short_ver="v0.4.0",
            commit_sha="1234567890abcdef",
            coverage={},
            archives_meta=[],
            prerelease=False,
            ai_gj={
                "phase": "GJ-2026-12-19.2",
                "total": 2709,
                "high_confidence": 2197,
                "needs_review": 512,
                "abstain": 0,
                "topo_errors": 0,
                "mean_iou": 0.863303,
            },
        )
        self.assertIn("v0.4.0 主な品質・設計改善", notes)
        self.assertNotIn("v0.3.0 主な品質・設計改善", notes)
        self.assertIn("naturalness.rs", notes)
        self.assertIn("GJ-2026-12-19.2", notes)
        self.assertIn("10,980 -> 394", notes)
        self.assertIn("268 (9.9%)", notes)
        self.assertIn("0.897", notes)
        self.assertIn("4-bit パリティ", notes)
        self.assertIn("58.22", notes)

    def test_v050_release_notes_highlight_p1_polish_and_v9_v6(self):
        notes = pkg.render_release_notes(
            version="bunsen-v0.5.0",
            short_ver="v0.5.0",
            commit_sha="1234567890abcdef",
            coverage={},
            archives_meta=[],
            prerelease=False,
            build_meta={
                "mincho_preset": "mincho-v9-bunsen",
                "gothic_preset": "gothic-v6-bunsen",
                "parts_profile": "bunsen-aesthetic",
            },
            ai_gj={
                "phase": "GJ-2026-12-19.3",
                "total": 2709,
                "high_confidence": 2218,
                "needs_review": 491,
                "abstain": 0,
                "topo_errors": 0,
                "mean_iou": 0.8620,
            },
        )
        self.assertIn("v0.5.0 主な品質・設計改善", notes)
        self.assertNotIn("v0.4.0 主な品質・設計改善", notes)
        self.assertIn("GJ-2026-12-19.3", notes)
        self.assertIn("62.4%", notes)
        self.assertIn("0.950", notes)
        self.assertIn("mincho-v9-bunsen", notes)
        self.assertIn("gothic-v6-bunsen", notes)
        self.assertIn("63.83", notes)

    def test_v060_release_notes_highlight_mincho_v10_and_w3b_p0_polish(self):
        notes = pkg.render_release_notes(
            version="bunsen-v0.6.0",
            short_ver="v0.6.0",
            commit_sha="1234567890abcdef",
            coverage={},
            archives_meta=[],
            prerelease=False,
            build_meta={
                "mincho_preset": "mincho-v10-bunsen",
                "gothic_preset": "gothic-v6-bunsen",
                "parts_profile": "bunsen-aesthetic",
            },
            ai_gj={
                "phase": "GJ-2026-12-19.4",
                "total": 2709,
                "high_confidence": 2333,
                "needs_review": 376,
                "abstain": 0,
                "topo_errors": 0,
                "mean_iou": 0.8618,
            },
        )
        self.assertIn("v0.6.0 主な品質・設計改善", notes)
        self.assertNotIn("v0.5.0 主な品質・設計改善", notes)
        self.assertIn("mincho-v10-bunsen", notes)
        self.assertIn("gothic-v6-bunsen", notes)
        self.assertIn("28 -> 47", notes)
        self.assertIn("GJ-2026-12-19.4", notes)
        self.assertIn("120 (4.4%)", notes)
        self.assertIn("65.8%", notes)
        self.assertIn("0.965", notes)
        self.assertIn("2,333", notes)

    def test_v070_release_notes_highlight_ai_gj_needs_review_and_p0_cleanup(self):
        notes = pkg.render_release_notes(
            version="bunsen-v0.7.0",
            short_ver="v0.7.0",
            commit_sha="1234567890abcdef",
            coverage={},
            archives_meta=[],
            prerelease=False,
            build_meta={
                "mincho_preset": "mincho-v10-bunsen",
                "gothic_preset": "gothic-v6-bunsen",
                "parts_profile": "bunsen-aesthetic",
            },
            ai_gj={
                "phase": "GJ-2026-12-20.3",
                "total": 2709,
                "high_confidence": 2656,
                "needs_review": 53,
                "abstain": 0,
                "topo_errors": 0,
                "mean_iou": 0.8620,
            },
        )
        self.assertIn("v0.7.0 主な品質・設計改善", notes)
        self.assertNotIn("v0.6.0 主な品質・設計改善", notes)
        self.assertIn("GJ-2026-12-20.3", notes)
        self.assertIn("2,656", notes)
        self.assertIn("98.0%", notes)
        self.assertIn("5 (0.2%)", notes)
        self.assertIn("0.977", notes)
        self.assertIn("mincho-v10-bunsen", notes)

    def test_v080_release_notes_highlight_four_pillars_and_ofl(self) -> None:
        notes = pkg.render_release_notes(
            version="bunsen-v0.8.0",
            short_ver="v0.8.0",
            commit_sha="1234567890abcdef",
            coverage={},
            archives_meta=[],
            prerelease=False,
            build_meta={
                "mincho_preset": "mincho-v10-bunsen",
                "gothic_preset": "gothic-v7-bunsen",
                "parts_profile": "bunsen-aesthetic",
            },
            ai_gj={
                "phase": "GJ-2026-12-20.3",
                "total": 2709,
                "high_confidence": 2656,
                "needs_review": 53,
                "abstain": 0,
                "topo_errors": 0,
                "mean_iou": 0.8620,
            },
        )
        self.assertIn("v0.8.0 主な品質・設計改善", notes)
        self.assertNotIn("v0.7.0 主な品質・設計改善", notes)
        self.assertIn("gothic-v7-bunsen", notes)
        self.assertIn("274", notes)
        self.assertIn("4,995", notes)
        self.assertIn("SIL Open Font License 1.1", notes)
        self.assertIn("OFL.txt", notes)
        self.assertIn("Reserved Font Name なし", notes)

    def test_v090_release_notes_highlight_four_waves_and_zero_p0(self) -> None:
        notes = pkg.render_release_notes(
            version="bunsen-v0.9.0",
            short_ver="v0.9.0",
            commit_sha="1234567890abcdef",
            coverage={},
            archives_meta=[],
            prerelease=False,
            build_meta={
                "mincho_preset": "mincho-v10-bunsen",
                "gothic_preset": "gothic-v7-bunsen",
                "parts_profile": "bunsen-aesthetic",
            },
            ai_gj={
                "phase": "GJ-2026-12-21.1",
                "total": 2709,
                "high_confidence": 2692,
                "needs_review": 17,
                "abstain": 0,
                "topo_errors": 0,
                "mean_iou": 0.8611,
            },
        )
        self.assertIn("v0.9.0 主な品質・設計改善", notes)
        self.assertNotIn("v0.8.0 主な品質・設計改善", notes)
        self.assertIn("GJ-2026-12-21.1", notes)
        self.assertIn("2,692", notes)
        self.assertIn("99.4%", notes)
        self.assertIn("2,283", notes)
        self.assertIn("279", notes)
        self.assertIn("文選箱", notes)
        self.assertIn("SIL Open Font License 1.1", notes)


if __name__ == "__main__":
    unittest.main()
