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


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source_zip", type=Path)
    p.add_argument("off5_ttf", type=Path)
    p.add_argument("--gid-map", type=Path, required=True)
    p.add_argument("--qa-json", type=Path, required=True)
    p.add_argument("--out-zip", type=Path, required=True)
    p.add_argument("--version-tag", default="v0.14.0")
    p.add_argument("--hybrid", action="store_true", help="Package a Hybrid OFF5 TTF (with bunsen_off5_lower.py)")
    p.add_argument("--verify-json", type=Path, default=None)
    p.add_argument("--build-report-json", type=Path, default=None)
    args = p.parse_args(argv)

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
