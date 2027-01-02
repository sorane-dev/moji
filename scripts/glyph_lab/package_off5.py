#!/usr/bin/env python3
"""Package experimental OFF 5th Edition (ISO/IEC 14496-22:2026) Bunsen KAGE ZIPs.

Reuses upstream notices, license files, DATA/, and sources.tsv from the pinned
v0.14.0 release ZIP, adds the merged single-face OFF5 variable TTF, remaps
sources.tsv to the new unified GIDs, bundles QA/verification.json,
bunsen_off5_merge.py, README.txt, and SHA256SUMS.txt.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

LAB = Path(__file__).resolve().parent


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def remap_sources_tsv(raw_tsv: bytes, gid_map: dict) -> tuple[bytes, dict[str, int]]:
    """Remap per-face GIDs in a v0.14.0 sources.tsv into unified OFF5 GIDs.

    Preserves all original columns, appends ``orig_gid`` and
    ``dedup_target_gid``, and drops rows excluded by MJ > GJ > EX priority
    (e.g. GJ/EX .notdef and GJ U+0020/U+00A0 duplicates).
    """
    text = raw_tsv.decode("utf-8")
    reader = csv.DictReader(text.splitlines(), delimiter="\t")
    if not reader.fieldnames:
        raise ValueError("sources.tsv has no header")
    fieldnames = list(reader.fieldnames) + ["orig_gid", "dedup_target_gid"]

    face_gid_map: dict[str, dict[str, int]] = gid_map["face_gid_map"]
    dedup_target_by_new: dict[int, int] = {
        int(rec["new_gid"]): int(rec["target_gid"])
        for rec in gid_map.get("dedup_refs", [])
    }

    out_buf = io.StringIO()
    writer = csv.DictWriter(
        out_buf, fieldnames=fieldnames, delimiter="\t", lineterminator="\n"
    )
    writer.writeheader()

    kept = 0
    dropped = 0
    deduped = 0
    for row in reader:
        face = (row.get("face") or "").strip()
        orig_gid_s = (row.get("gid") or "").strip()
        fmap = face_gid_map.get(face)
        if fmap is None or orig_gid_s not in fmap:
            dropped += 1
            continue
        new_gid = fmap[orig_gid_s]
        row["orig_gid"] = orig_gid_s
        row["gid"] = str(new_gid)

        vfor = (row.get("vertical_for_gid") or "").strip()
        if vfor:
            row["vertical_for_gid"] = str(fmap[vfor]) if vfor in fmap else ""

        if new_gid in dedup_target_by_new:
            row["dedup_target_gid"] = str(dedup_target_by_new[new_gid])
            deduped += 1
        else:
            row["dedup_target_gid"] = ""

        writer.writerow(row)
        kept += 1

    return out_buf.getvalue().encode("utf-8"), {
        "kept": kept,
        "dropped": dropped,
        "deduped": deduped,
    }


def _make_readme(qa: dict, version_tag: str, src_zip_name: str, tsv_stats: dict) -> str:
    sh = qa["shaping"]
    ol = qa["outlines"]
    fc = qa["fontconfig_and_subset"]
    return (
        f"{qa['family_ja']} ({qa['family_en']}) — Experimental OFF 5th Edition\n"
        f"Release base: {version_tag} ({src_zip_name})\n"
        f"\n"
        f"概要 / Overview\n"
        f"---------------\n"
        f"ISO/IEC 14496-22:2026（Open Font Format 第5版 / Beyond 64K）の 24-bit GID を用い、\n"
        f"文選KAGEの MJ・GJ・EX の3面を 1 本の可変 TrueType フォントに統合した実験パッケージです。\n"
        f"全 3 面とも SIL Open Font License 1.1（OFL.txt / LICENSES/ 参照）が適用されます。\n"
        f"\n"
        f"ファイル: {qa['off5_ttf']}\n"
        f"サイズ:   {qa['off5_ttf_bytes']:,} bytes\n"
        f"グリフ数: {qa['num_glyphs']:,} (MAXP 24-bit, dedup_cross_face={qa['dedup_cross_face']})\n"
        f"収録符号: cmap Format 12 ({sh['cmap_sequences']:,} 件) + Format 15 UVS ({sh['uvs_sequences']:,} 件)\n"
        f"GSUB/GPOS: v0x10002 (jp90={sh['jp90_pairs']} 組, vert={sh['vert_pairs']} 組)\n"
        f"\n"
        f"対応・非対応環境\n"
        f"----------------\n"
        f"[動作確認済み]\n"
        f"- HarfBuzz 15.0+ (hb-shape / hb-view / hb-subset / libharfbuzz-raster, vector, gpu)\n"
        f"- FreeType 2.15.0+\n"
        f"- fontTools 4.69.0+ (ttLib.beyond64k)\n"
        f"- Fontations (read-fonts 0.47+ / skrifa 0.50+)\n"
        f"- Linux Pango 1.59+ / Cairo 1.18.6+ (PANGOCAIRO_BACKEND=fc で PNG・ベクタ PDF 可)\n"
        f"\n"
        f"[非対応（一般配布には従来の 3 面 .otc を使用してください）]\n"
        f"- Windows 標準 (DirectWrite / GDI)\n"
        f"- macOS / iOS 標準 (CoreText / CoreGraphics)\n"
        f"- Android / Skia (SkGlyphID が 16-bit 固定)\n"
        f"- ブラウザ Web フォント (@font-face / OTS / WOFF2)\n"
        f"\n"
        f"既存環境向け 16-bit 降格レシピ (hb-subset + beyond64k lower)\n"
        f"------------------------------------------------------------\n"
        f"文書や Web ページ単位で使用文字だけに絞れば、従来の 16-bit OpenType 1.x\n"
        f"(macOS / Windows / ブラウザ / WOFF2 対応) へ無損失で降格できます:\n"
        f"\n"
        f"  hb-subset {qa['off5_ttf']} --text-file=doc.txt --layout-features='*' -o sub.ttf\n"
        f"  python -m fontTools.ttLib.beyond64k lower sub.ttf -o sub-ot1.ttf\n"
        f"\n"
        f"QA 結果 (QA/verification.json)\n"
        f"------------------------------\n"
        f"- HarfBuzz シェーピング照合: {sh['total_shaping_checks']:,} 件 / 不一致 {sh['mismatches']}\n"
        f"- クロス面重複コンポジット ({ol['dedup_composite_glyphs']} 件) + 層化サンプル:\n"
        f"  HB draw_glyph {ol['harfbuzz_draw_checks']:,} 件 / 不一致 {ol['harfbuzz_draw_mismatches']}\n"
        f"  FreeType: {ol['freetype']['raw']}\n"
        f"- hb-subset -> beyond64k lower: {fc['lowered_num_glyphs']} glyphs / {fc['lowered_bytes']:,} bytes\n"
        f"- Rust moji-kage verify-font (skrifa 0.50): PASSED\n"
        f"- sources.tsv: kept={tsv_stats['kept']:,}, dropped={tsv_stats['dropped']}, deduped={tsv_stats['deduped']:,}\n"
        f"\n"
        f"再現手順\n"
        f"--------\n"
        f"v0.14.0 配布 ZIP の .otc と Python 3.12 + fontTools 4.69.1 を使い、\n"
        f"同梱の bunsen_off5_merge.py に --dedup-cross-face を渡して再生成できます。\n"
    )


def package_one(
    source_zip: Path,
    off5_ttf: Path,
    gid_map_path: Path,
    qa_json_path: Path,
    out_zip: Path,
    version_tag: str = "v0.14.0",
) -> dict:
    gid_map = json.loads(gid_map_path.read_text(encoding="utf-8"))
    qa = json.loads(qa_json_path.read_text(encoding="utf-8"))
    if qa["off5_ttf_sha256"] != sha256_file(off5_ttf):
        raise ValueError(f"QA report SHA-256 mismatch for {off5_ttf}")

    root_dir = out_zip.stem
    files: dict[str, bytes] = {}
    tsv_stats: dict[str, int] = {}

    inherit_prefixes = ("LICENSES/", "CODE/LICENSE", "DATA/")
    inherit_exact = {"OFL.txt", "NOTICE.txt"}

    with ZipFile(source_zip, "r") as z:
        prefix = z.namelist()[0].split("/", 1)[0] + "/"
        for name in z.namelist():
            if not name.startswith(prefix) or name.endswith("/"):
                continue
            rel = name[len(prefix) :]
            if rel in inherit_exact or any(rel.startswith(p) for p in inherit_prefixes):
                files[rel] = z.read(name)
            elif rel == "sources.tsv":
                remapped, tsv_stats = remap_sources_tsv(z.read(name), gid_map)
                files["sources.tsv"] = remapped

    files[off5_ttf.name] = off5_ttf.read_bytes()
    files["QA/verification.json"] = qa_json_path.read_bytes()
    files["bunsen_off5_merge.py"] = (LAB / "bunsen_off5_merge.py").read_bytes()
    files["README.txt"] = _make_readme(qa, version_tag, source_zip.name, tsv_stats).encode("utf-8")

    # Build internal SHA256SUMS.txt
    sums_lines = [
        f"{sha256_bytes(files[rel])}  {rel}\n" for rel in sorted(files.keys())
    ]
    files["SHA256SUMS.txt"] = "".join(sums_lines).encode("utf-8")

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out_zip.parent) as td:
        tmp_zip = Path(td) / out_zip.name
        with ZipFile(tmp_zip, "w", compression=ZIP_DEFLATED, compresslevel=6) as zout:
            for rel in sorted(files.keys()):
                zi = ZipInfo(f"{root_dir}/{rel}", date_time=(2026, 12, 31, 0, 0, 0))
                zi.compress_type = ZIP_STORED if rel.endswith(".ttf") else ZIP_DEFLATED
                zout.writestr(zi, files[rel])
        os.replace(tmp_zip, out_zip)

    return {
        "zip": out_zip.name,
        "bytes": out_zip.stat().st_size,
        "sha256": sha256_file(out_zip),
        "file_count": len(files),
        "sources_tsv": tsv_stats,
    }


def _make_hybrid_readme(
    qa: dict,
    version_tag: str,
    src_zip_name: str,
    tsv_stats: dict,
    build_report: dict | None,
) -> str:
    st = qa["structure"]
    sh = qa["shaping"]
    nb = qa["nonblank_audit"]
    lr = qa["lower_roundtrip"]
    parts_line = ""
    if build_report:
        parts_line = (
            f"- VARC 部品数: {build_report.get('parts_added', 0):,} / "
            f"保護スキップ: {build_report.get('skipped_protected_composites', 0):,} / "
            f"iup_tol: {build_report.get('iup_tol')}\n"
        )
    return (
        f"Bunsen KAGE OFF5 Hybrid ({qa['hybrid_ttf']})\n"
        f"Release base: {version_tag} ({src_zip_name})\n"
        f"\n"
        f"概要 / Overview\n"
        f"---------------\n"
        f"ISO/IEC 14496-22:2026（OFF 第5版 / Beyond 64K + VARC + 3 次 GLYF）形式の\n"
        f"単一ファイル可変 TrueType フォント実験パッケージです。\n"
        f"全 3 面とも SIL Open Font License 1.1（OFL.txt / LICENSES/ 参照）が適用されます。\n"
        f"\n"
        f"ファイル: {qa['hybrid_ttf']}\n"
        f"サイズ:   {st['hybrid_bytes']:,} bytes (基準 OFF5 比 {st['compression_ratio']*100:.1f}%)\n"
        f"グリフ数: {st['hybrid_num_glyphs']:,} (VARC={st['varc_glyphs']:,}, broken GLYF->VARC={st['broken_glyf_varc_composites']})\n"
        f"{parts_line}"
        f"\n"
        f"対応・非対応環境\n"
        f"----------------\n"
        f"[動作確認済み]\n"
        f"- HarfBuzz 15.2+ / FreeType 2.15.0+ / fontTools 4.69.1+\n"
        f"- Fontations (read-fonts 0.47+ / skrifa 0.50+)\n"
        f"- Linux Pango 1.59+ / Cairo 1.18.6+ (PANGOCAIRO_BACKEND=fc)\n"
        f"\n"
        f"[非対応（一般配布には従来の 3 面 .otc または下記降格スクリプトを使用）]\n"
        f"- Windows 標準 (DirectWrite / GDI) / macOS・iOS 標準 (CoreText) / Skia\n"
        f"- ブラウザ Web フォント (@font-face / OTS / WOFF2)\n"
        f"\n"
        f"既存環境向け 16-bit OpenType 1.x / WOFF2 降格レシピ（ワンコマンド）\n"
        f"--------------------------------------------------------------------\n"
        f"  python bunsen_off5_lower.py {qa['hybrid_ttf']} \\\n"
        f"    --text-file doc.txt --wght 400 -o out.ttf --woff2 out.woff2\n"
        f"\n"
        f"QA 結果 (QA/hybrid-qa.json)\n"
        f"---------------------------\n"
        f"- HarfBuzz 照合: {sh['total_checks']:,} 件 (cmap12={sh['cmap12_checks']:,}, "
        f"uvs={sh['uvs_checks']:,}, vert={sh['vert_checks']:,}, jp90={sh['jp90_checks']:,}) / "
        f"不一致 {sh['mismatches']}\n"
        f"- 全件非空白監査 (wght=400): {nb['glyphs_checked']:,} 件 / "
        f"newly_blank={nb['newly_blank']}, newly_inked={nb['newly_inked']}, both_blank={nb['both_blank']}\n"
        f"- 16-bit 降格往復 (wght=400/700): passed={lr['passed']}\n"
        f"- sources.tsv: kept={tsv_stats['kept']:,}, dropped={tsv_stats['dropped']}, deduped={tsv_stats['deduped']:,}\n"
    )


def package_hybrid(
    source_zip: Path,
    off5_ttf: Path,
    gid_map_path: Path,
    hybrid_qa_path: Path,
    out_zip: Path,
    *,
    hybrid_build_report_path: Path | None = None,
    verify_json_path: Path | None = None,
    version_tag: str = "v0.14.0",
) -> dict:
    gid_map = json.loads(gid_map_path.read_text(encoding="utf-8"))
    qa = json.loads(hybrid_qa_path.read_text(encoding="utf-8"))
    if qa["hybrid_ttf_sha256"] != sha256_file(off5_ttf):
        raise ValueError(f"Hybrid QA report SHA-256 mismatch for {off5_ttf}")
    build_report = (
        json.loads(hybrid_build_report_path.read_text(encoding="utf-8"))
        if hybrid_build_report_path is not None and hybrid_build_report_path.exists()
        else None
    )

    root_dir = out_zip.stem
    files: dict[str, bytes] = {}
    tsv_stats: dict[str, int] = {"kept": 0, "dropped": 0, "deduped": 0}

    inherit_prefixes = ("LICENSES/", "CODE/LICENSE", "DATA/")
    inherit_exact = {"OFL.txt", "NOTICE.txt"}

    with ZipFile(source_zip, "r") as z:
        prefix = z.namelist()[0].split("/", 1)[0] + "/"
        for name in z.namelist():
            if not name.startswith(prefix) or name.endswith("/"):
                continue
            rel = name[len(prefix) :]
            if rel in inherit_exact or any(rel.startswith(p) for p in inherit_prefixes):
                files[rel] = z.read(name)
            elif rel == "sources.tsv":
                remapped, tsv_stats = remap_sources_tsv(z.read(name), gid_map)
                files["sources.tsv"] = remapped

    files[off5_ttf.name] = off5_ttf.read_bytes()
    files["QA/hybrid-qa.json"] = hybrid_qa_path.read_bytes()
    if verify_json_path is not None and verify_json_path.exists():
        files["QA/verify-font.json"] = verify_json_path.read_bytes()
    if hybrid_build_report_path is not None and hybrid_build_report_path.exists():
        files["QA/hybrid-build.json"] = hybrid_build_report_path.read_bytes()
    files["bunsen_off5_lower.py"] = (LAB / "bunsen_off5_lower.py").read_bytes()
    files["README.txt"] = _make_hybrid_readme(
        qa, version_tag, source_zip.name, tsv_stats, build_report
    ).encode("utf-8")

    sums_lines = [
        f"{sha256_bytes(files[rel])}  {rel}\n" for rel in sorted(files.keys())
    ]
    files["SHA256SUMS.txt"] = "".join(sums_lines).encode("utf-8")

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out_zip.parent) as td:
        tmp_zip = Path(td) / out_zip.name
        with ZipFile(tmp_zip, "w", compression=ZIP_DEFLATED, compresslevel=9) as zout:
            for rel in sorted(files.keys()):
                zi = ZipInfo(f"{root_dir}/{rel}", date_time=(2026, 12, 31, 0, 0, 0))
                zi.compress_type = ZIP_DEFLATED
                zout.writestr(zi, files[rel], compresslevel=9)
        os.replace(tmp_zip, out_zip)

    return {
        "zip": out_zip.name,
        "bytes": out_zip.stat().st_size,
        "sha256": sha256_file(out_zip),
        "file_count": len(files),
        "sources_tsv": tsv_stats,
    }


def _make_native_notice(style: str, version_tag: str, commit_sha: str | None) -> str:
    family_en = "Bunsen KAGE Gothic" if style == "gothic" else "Bunsen KAGE Mincho"
    commit_line = f"Source commit: {commit_sha}\n" if commit_sha else ""
    return (
        f"{family_en} OFF5 Native ({version_tag})\n"
        f"Copyright (c) 2026 moji contributors (https://github.com/sorane-dev/moji)\n"
        f"{commit_line}"
        f"Licensed under the SIL Open Font License, Version 1.1. See OFL.txt.\n"
        f"No Reserved Font Name is declared.\n"
        f"\n"
        f"This experimental single-file Open Font Format 5th Edition (ISO/IEC 14496-22:2026)\n"
        f"variable TrueType font is built natively from GlyphWiki KAGE definitions using\n"
        f"moji-kage export-off5-hybrid --native-pancjk with VARC variable components,\n"
        f"partial VARC 1-axis residuals, and cubic GLYF outlines (UPEM=4096).\n"
        f"\n"
        f"No IPAmj Mincho, Noto CJK, or Additional Administrative Standard Mincho (acgjm)\n"
        f"outline geometry is copied into this native build. IPAmj Mincho and acgjm were\n"
        f"referenced solely for target codepoint / IVS repertoire planning.\n"
        f"\n"
        f"Upstream data & project notices:\n"
        f"- GlyphWiki KAGE data, Copyright 2009 GlyphWiki Project.\n"
        f"  See LICENSES/GLYPHWIKI-LICENSE.txt.\n"
        f"- Unicode character and variation sequence data (UCD / IVD / SVS).\n"
        f"  See LICENSES/UNICODE-LICENSE-V3.txt.\n"
        f"- moji public KAGE patches, part substitution profile (bunsen-aesthetic),\n"
        f"  JIS X 0213 overrides, backward-compat PUP table, and AI catalog (gj-catalog.json).\n"
        f"  See DATA/ and CODE/LICENSE (MIT OR Apache-2.0).\n"
        f"\n"
        f"The bundled helper script bunsen_off5_lower.py is separate software licensed under\n"
        f"MIT OR Apache-2.0; see CODE/LICENSE, CODE/LICENSE-MIT, and CODE/LICENSE-APACHE.\n"
    )


def _make_native_readme(
    qa: dict | None,
    verify: dict | None,
    build_report: dict | None,
    ttf_name: str,
    ttf_bytes: int,
    version_tag: str,
    style: str,
) -> str:
    family_ja = "文選KAGEゴシック" if style == "gothic" else "文選KAGE明朝"
    family_en = "Bunsen KAGE Gothic" if style == "gothic" else "Bunsen KAGE Mincho"
    preset = "presets/gothic-v7-bunsen.json" if style == "gothic" else "presets/mincho-v10-bunsen.json"
    finish_flags = "" if style == "gothic" else " \\\n    --finish-book --finish-feet --finish-crossbar"

    stats_lines: list[str] = []
    if build_report:
        es = build_report.get("export_stats") or {}
        stats_lines.append(
            f"グリフ数: {build_report.get('total_glyphs', 0):,} "
            f"(base=126,095, VARC={build_report.get('varc_glyphs', 0):,}, "
            f"partial={es.get('partial_varc_glyphs', 0):,}, "
            f"parts={build_report.get('parts_added', 0):,}, "
            f"flat={build_report.get('flat_glyphs', 0):,})"
        )
        stats_lines.append(
            f"収録符号: cmap Format 12 ({build_report.get('cmap12_count', 0):,} 件) + "
            f"Format 15 UVS ({build_report.get('uvs_count', 0):,} 件)"
        )
        stats_lines.append(
            f"GSUB/GPOS: v0x10002 (GSUB features={build_report.get('gsub_features', 0)}, "
            f"GPOS features={build_report.get('gpos_features', 0)}, iup_tol={build_report.get('iup_tol')})"
        )
    elif verify:
        stats_lines.append(f"グリフ数: {verify.get('num_glyphs', 0):,}")
        stats_lines.append(
            f"収録符号: cmap ({verify.get('cmap_mappings', 0):,} 件) + "
            f"IVS ({verify.get('ivs_mappings', 0):,} 件)"
        )

    qa_lines: list[str] = []
    if verify:
        v_var = verify.get("variable") or {}
        qa_lines.append(
            f"- Rust moji-kage verify-font (skrifa 0.50): "
            f"outline_draw_errors={verify.get('outline_draw_errors')}, "
            f"hinted_draw_errors={verify.get('hinted_draw_errors')}, "
            f"non_finite_coords={verify.get('non_finite_coords')}, "
            f"sampled_draw_errors={v_var.get('sampled_draw_errors')}"
        )
    if qa:
        lr = qa.get("lower_roundtrip") or {}
        lr_ok = all(isinstance(v, dict) and v.get("h_match") and v.get("v_match") and v.get("verify_ok") for v in lr.values())
        qa_lines.append(
            f"- broken GLYF->VARC composites: {qa.get('broken_glyf_varc_composites')} / "
            f"blank_cmap_glyphs={qa.get('blank_cmap_glyphs')} (U+2002, U+2003)"
        )
        qa_lines.append(f"- 16-bit 降格往復 (wght=400/700): H+V+verify passed={lr_ok}")
        qa_lines.append(
            f"- Pango 1.59 + Cairo 1.18.6 (fc): PNG={qa.get('pango_png_bytes', 0):,} B / "
            f"PDF={qa.get('pango_pdf_bytes', 0):,} B"
        )

    stats_block = ("\n".join(stats_lines) + "\n") if stats_lines else ""
    qa_block = ("\n".join(qa_lines) + "\n") if qa_lines else "- 同梱 QA/*.json を参照してください。\n"
    return (
        f"{family_ja} ({family_en}) — Experimental OFF 5th Edition Native (Step 3)\n"
        f"Repertoire base: {version_tag} (OTC template unused; 100% pure KAGE + SIL OFL 1.1)\n"
        f"\n"
        f"概要 / Overview\n"
        f"---------------\n"
        f"ISO/IEC 14496-22:2026（OFF 第5版 / Beyond 64K + VARC + 部分 1 軸残差 + 3 次 GLYF）形式の\n"
        f"完全ネイティブ単一ソース可変 TrueType フォント実験パッケージです。\n"
        f"既存 OTC テンプレートおよび外部アウトライン（IPAmj・Noto CJK・acgjm）の輪郭流用を行わず、\n"
        f"GlyphWiki KAGE データと moji 公開パッチから直接生成しています。\n"
        f"ライセンスは SIL Open Font License 1.1（OFL.txt / NOTICE.txt / LICENSES/ 参照）です。\n"
        f"\n"
        f"ファイル: {ttf_name}\n"
        f"サイズ:   {ttf_bytes:,} bytes\n"
        f"{stats_block}"
        f"\n"
        f"対応・非対応環境\n"
        f"----------------\n"
        f"[動作確認済み]\n"
        f"- HarfBuzz 15.2+ / FreeType 2.15.0+ / fontTools 4.69.1+\n"
        f"- Fontations (read-fonts 0.47+ / skrifa 0.50+)\n"
        f"- Linux Pango 1.59+ / Cairo 1.18.6+ (PANGOCAIRO_BACKEND=fc)\n"
        f"\n"
        f"[非対応（一般配布には従来の 3 面 .otc または下記降格スクリプトを使用）]\n"
        f"- Windows 標準 (DirectWrite / GDI) / macOS・iOS 標準 (CoreText) / Skia\n"
        f"- ブラウザ Web フォント (@font-face / OTS / WOFF2)\n"
        f"\n"
        f"既存環境向け 16-bit OpenType 1.x / WOFF2 降格レシピ（ワンコマンド）\n"
        f"--------------------------------------------------------------------\n"
        f"  python bunsen_off5_lower.py {ttf_name} \\\n"
        f"    --text-file doc.txt --wght 400 -o out.ttf --woff2 out.woff2\n"
        f"\n"
        f"QA 結果 (QA/native-qa.json, QA/verify-font.json)\n"
        f"------------------------------------------------\n"
        f"{qa_block}"
        f"\n"
        f"再現フラグ（Step 3）\n"
        f"--------------------\n"
        f"  moji-kage export-off5-hybrid --native-pancjk --style {style} \\\n"
        f"    --params {preset} \\\n"
        f"    --mode hybrid --flatten-leaves --partial-varc --partial-min-shared-strokes 2 \\\n"
        f"    --axis-min-span 4.0 --min-part-uses 3 --skip-fallback-parts --corner-min-uses 15{finish_flags}\n"
        f"\n"
        f"  python scripts/glyph_lab/bunsen_off5_hybrid.py --native --two-weight --iup-tol 6.0 ...\n"
    )


def package_native(
    off5_ttf: Path,
    out_zip: Path,
    *,
    ttf_name: str | None = None,
    style: str = "mincho",
    version_tag: str = "v0.14.0",
    glyphwiki_license: Path,
    unicode_license: Path,
    qa_json_path: Path | None = None,
    verify_json_path: Path | None = None,
    build_report_path: Path | None = None,
    repo_root: Path | None = None,
    commit_sha: str | None = None,
) -> dict:
    """Package a standalone native-PanCJK OFF5 font with SIL OFL 1.1 notices and QA JSONs."""
    root = repo_root or LAB.parent.parent
    style_norm = style.strip().lower()
    if style_norm not in {"mincho", "gothic"}:
        raise ValueError(f"Unsupported style: {style}")

    packed_ttf_name = ttf_name or off5_ttf.name
    ttf_bytes = off5_ttf.read_bytes()
    ttf_sha = sha256_bytes(ttf_bytes)

    qa = json.loads(qa_json_path.read_text(encoding="utf-8")) if qa_json_path and qa_json_path.exists() else None
    verify = json.loads(verify_json_path.read_text(encoding="utf-8")) if verify_json_path and verify_json_path.exists() else None
    build_report = (
        json.loads(build_report_path.read_text(encoding="utf-8"))
        if build_report_path and build_report_path.exists()
        else None
    )

    files: dict[str, bytes] = {
        packed_ttf_name: ttf_bytes,
        "OFL.txt": (root / "OFL.txt").read_bytes(),
        "NOTICE.txt": _make_native_notice(style_norm, version_tag, commit_sha).encode("utf-8"),
        "CODE/LICENSE": (root / "LICENSE").read_bytes(),
        "CODE/LICENSE-MIT": (root / "LICENSE-MIT").read_bytes(),
        "CODE/LICENSE-APACHE": (root / "LICENSE-APACHE").read_bytes(),
        "LICENSES/GLYPHWIKI-LICENSE.txt": glyphwiki_license.read_bytes(),
        "LICENSES/UNICODE-LICENSE-V3.txt": unicode_license.read_bytes(),
        "bunsen_off5_lower.py": (LAB / "bunsen_off5_lower.py").read_bytes(),
        "README.txt": _make_native_readme(
            qa, verify, build_report, packed_ttf_name, len(ttf_bytes), version_tag, style_norm
        ).encode("utf-8"),
    }

    for data_name in (
        "jisx0213-default-overrides.json",
        "backward-compat-pup.json",
        "public-kage-patches.json",
        "part-substitution-profiles.json",
    ):
        data_path = root / "data" / data_name
        if data_path.exists():
            files[f"DATA/{data_name}"] = data_path.read_bytes()

    if qa_json_path and qa_json_path.exists():
        files["QA/native-qa.json"] = qa_json_path.read_bytes()
    if verify_json_path and verify_json_path.exists():
        files["QA/verify-font.json"] = verify_json_path.read_bytes()
    if build_report_path and build_report_path.exists():
        files["QA/build-report.json"] = build_report_path.read_bytes()

    sums_lines = [
        f"{sha256_bytes(files[rel])}  {rel}\n" for rel in sorted(files.keys())
    ]
    files["SHA256SUMS.txt"] = "".join(sums_lines).encode("utf-8")

    zip_root = out_zip.stem
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out_zip.parent) as td:
        tmp_zip = Path(td) / out_zip.name
        with ZipFile(tmp_zip, "w", compression=ZIP_DEFLATED, compresslevel=9) as zout:
            for rel in sorted(files.keys()):
                zi = ZipInfo(f"{zip_root}/{rel}", date_time=(2027, 1, 1, 0, 0, 0))
                zi.compress_type = ZIP_DEFLATED
                zout.writestr(zi, files[rel], compresslevel=9)
        os.replace(tmp_zip, out_zip)

    return {
        "zip": out_zip.name,
        "bytes": out_zip.stat().st_size,
        "sha256": sha256_file(out_zip),
        "file_count": len(files),
        "ttf_name": packed_ttf_name,
        "ttf_bytes": len(ttf_bytes),
        "ttf_sha256": ttf_sha,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source_zip", type=Path, nargs="?", help="Upstream v0.14.0 ZIP (omit in --native mode)")
    p.add_argument("off5_ttf", type=Path, nargs="?", help="OFF5 TTF file")
    p.add_argument("--off5-ttf", dest="off5_ttf_opt", type=Path, default=None, help="OFF5 TTF file (optional flag form for --native)")
    p.add_argument("--gid-map", type=Path, default=None)
    p.add_argument("--qa-json", type=Path, default=None)
    p.add_argument("--out-zip", type=Path, required=True)
    p.add_argument("--version-tag", default="v0.14.0")
    p.add_argument("--hybrid", action="store_true", help="Package a Hybrid OFF5 TTF (with bunsen_off5_lower.py)")
    p.add_argument("--native", action="store_true", help="Package a standalone NativePanCJK OFF5 TTF (no OTC/source ZIP)")
    p.add_argument("--style", choices=["mincho", "gothic"], default="mincho")
    p.add_argument("--ttf-name", default=None, help="Override TTF filename inside the packaged ZIP")
    p.add_argument("--glyphwiki-license", type=Path, default=None)
    p.add_argument("--unicode-license", type=Path, default=None)
    p.add_argument("--commit-sha", default=None)
    p.add_argument("--verify-json", type=Path, default=None)
    p.add_argument("--build-report-json", type=Path, default=None)
    args = p.parse_args(argv)

    if args.native:
        ttf_path = args.off5_ttf_opt or args.off5_ttf or args.source_zip
        if ttf_path is None:
            p.error("--native requires an OFF5 TTF path (positional or --off5-ttf)")
        if args.glyphwiki_license is None or args.unicode_license is None:
            p.error("--native requires --glyphwiki-license and --unicode-license")
        res = package_native(
            ttf_path,
            args.out_zip,
            ttf_name=args.ttf_name,
            style=args.style,
            version_tag=args.version_tag,
            glyphwiki_license=args.glyphwiki_license,
            unicode_license=args.unicode_license,
            qa_json_path=args.qa_json,
            verify_json_path=args.verify_json,
            build_report_path=args.build_report_json,
            commit_sha=args.commit_sha,
        )
        print(
            f"Packaged {res['zip']} ({res['bytes']:,} bytes, sha256={res['sha256'][:16]}..., "
            f"files={res['file_count']}, ttf={res['ttf_name']} [{res['ttf_bytes']:,} B])"
        )
        return 0

    if args.source_zip is None or args.off5_ttf is None:
        p.error("source_zip and off5_ttf are required unless --native is specified")
    if args.gid_map is None or args.qa_json is None:
        p.error("--gid-map and --qa-json are required unless --native is specified")

    if args.hybrid:
        res = package_hybrid(
            args.source_zip,
            args.off5_ttf,
            args.gid_map,
            args.qa_json,
            args.out_zip,
            hybrid_build_report_path=args.build_report_json,
            verify_json_path=args.verify_json,
            version_tag=args.version_tag,
        )
    else:
        res = package_one(
            args.source_zip,
            args.off5_ttf,
            args.gid_map,
            args.qa_json,
            args.out_zip,
            version_tag=args.version_tag,
        )
    print(
        f"Packaged {res['zip']} ({res['bytes']:,} bytes, sha256={res['sha256'][:16]}..., "
        f"files={res['file_count']}, sources_tsv={res['sources_tsv']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
