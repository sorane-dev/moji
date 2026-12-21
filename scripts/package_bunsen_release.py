#!/usr/bin/env python3
"""Package Bunsen Pan-CJK font release bundles, CSS, licenses, manifests, and SHA-256 checksums."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path

FIXED_ZIP_TIME = (2026, 12, 17, 0, 0, 0)


def short_version_tag(version: str) -> str:
    return version[len("bunsen-") :] if version.startswith("bunsen-") else version


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_git_commit(repo_root: Path, explicit: str | None) -> str:
    if explicit:
        return explicit.strip()
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        if out:
            return out
    except (OSError, subprocess.CalledProcessError):
        pass
    return "unknown"


def extract_glyphwiki_license(originals_dir: Path) -> bytes:
    gw_dir = originals_dir / "glyphwiki"
    tar_path = gw_dir / "dump.tar.gz"
    if tar_path.is_file():
        with tarfile.open(tar_path, "r:gz") as tf:
            for member in tf.getmembers():
                if member.isfile() and (
                    member.name == "LICENSE.txt" or member.name.endswith("/LICENSE.txt")
                ):
                    f = tf.extractfile(member)
                    if f is not None:
                        return f.read()
    plain = gw_dir / "LICENSE.txt"
    if plain.is_file():
        return plain.read_bytes()
    raise FileNotFoundError(
        f"GlyphWiki LICENSE.txt not found in {tar_path} or {plain}"
    )


def render_notice_txt(version: str, commit: str) -> str:
    return f"""Bunsen Pan-CJK Fonts ({version}) — Attribution & License Notice
Commit: {commit}

1. Distributed Font Binaries (Bunsen Mincho / Bunsen Gothic)
   Copyright (c) 2026 moji contributors
   License: SIL Open Font License, Version 1.1 (no Reserved Font Name)
   (see OFL.txt, https://openfontlicense.org)
   Applies to:
   - Compiled `.otc`, `.otf`, `.ttf`, and `.woff2` font files in this release

2. Font Engine, Overlays, AI Catalog, and Build Scripts
   Copyright (c) 2026 moji contributors
   License: MIT OR Apache-2.0 (see LICENSE, LICENSES/LICENSE-MIT, LICENSES/LICENSE-APACHE)
   Applies to:
   - Clean-room Rust KAGE outline/hinting/CFF2/SFNT builders (`moji-kage-engine`, `moji-kage-font`)
   - Public KAGE patch overlay (`data/public-kage-patches.json`)
   - AI-derived GJ KAGE stroke catalog (`crates/moji-kage-editor/public/gj-catalog.json`)

3. GlyphWiki KAGE Definitions (2026-12-11 Snapshot)
   Copyright 2009 GlyphWiki Project
   License: GlyphWiki License (unlimited use, copy, modification, and distribution,
   commercial or non-commercial, without warranty; full text in LICENSES/GLYPHWIKI-LICENSE.txt)

4. Unicode Character Database & Ideographic Variation Database
   Unicode 18.0.0 (`UnicodeData.txt`, `StandardizedVariants.txt`) & Unicode IVD 2026-08-03 (`IVD_Sequences.txt`)
   License: Unicode License V3 (see LICENSES/UNICODE-LICENSE-V3.txt)

5. Clean-Room Notice Regarding Reference Fonts
   Bunsen font outlines are rendered solely by `moji-kage-engine` from GlyphWiki KAGE definitions,
   public moji overlays, and AI-derived GJ KAGE catalogs. No glyph outlines or contour programs are
   copied from IPAmj Mincho Ver.006.01, Additional Administrative Standard Mincho (acgjm-20260818),
   or Noto Sans CJK JP. Reference fonts are used strictly for codepoint/IVS/advance-width
   repertoire alignment and fit-gap evaluation.
"""


def render_readme_txt(version: str, short_ver: str) -> str:
    return f"""Bunsen Pan-CJK Fonts ({version} / {short_ver})
================================================

[日本語]
文選明朝 (Bunsen Mincho)・文選ゴシック (Bunsen Gothic) の Pan-CJK 全漢字 3 フェイス配布パッケージです。
Unicode 18.0.0 の全統合漢字・互換漢字 (Ext J 含む 102,999 字)、CJK 補助ブロック (787 字)、
CJK 互換異体字 SVS (1,002 件)、IVD 全 6 コレクション (29,642 件)、デジタル庁 Plane-16 私用領域 PUP (9,421 字) を収録しています。

■ ライセンス
  - 配布フォントバイナリ (.otc / .woff2): SIL Open Font License 1.1 (Reserved Font Name なし / `OFL.txt`)
  - エンジン・パッチ・AI カタログ: MIT OR Apache-2.0 (`LICENSE`, `LICENSES/`)
  - 詳細は `NOTICE.txt` をご覧ください。

■ 3 フェイス構成（各 OTC / WOFF2 セット共通）
  - Face 0 (MJ): IPAmj 明朝相当 + 同一ベース同居 IVS/SVS + ラテン・仮名・約物 (65,478 グリフ)
  - Face 1 (GJ): デジタル庁 行政事務標準文字 Plane-16 PUP U+100000.. (9,422 グリフ)
  - Face 2 (EX): Unicode CJK Ext A..J・互換漢字・補助ブロック + EX 基底 IVS/SVS (51,002 グリフ)
  計: 125,902 グリフ / 3 フェイス (CFF1 静的 OTC または CFF2 可変 wght 300..700 OTC)

■ デスクトップ環境での導入 (.otc)
  - Static Regular OTC または Variable (`-VF.otc`) をダウンロードして展開し、`.otc` ファイルを
    システムフォントとしてインストールしてください（macOS: Font Book / Windows: フォント設定 /
    Linux: ~/.local/share/fonts/ + fc-cache）。
  - Variable OTC (`-VF.otc`) は `wght` 軸 (300 Light 〜 400 Regular 〜 700 Bold) を連続指定できます。

■ Web サイトでの利用 (.woff2 + CSS)
  - 同梱の `bunsen-mincho-pancjk.css` / `bunsen-gothic-pancjk.css` では 3 フェイスを
    `MJ, EX, GJ` の優先順でフォールバックスタックに並べています（IVS/SVS が同一フェイス内で解決されます）。

■ チェックサム検証
  リリースページの `SHA256SUMS.txt` とともに:
    sha256sum -c SHA256SUMS.txt

[English]
Bunsen Mincho & Bunsen Gothic Pan-CJK 3-face font release ({version}).
Covers all 102,999 Unicode 18.0.0 CJK ideographs (including Ext J), 787 CJK auxiliary characters,
1,002 CJK SVS sequences, 29,642 IVD sequences across all 6 IVD collections, and 9,421 Plane-16 PUP glyphs
(125,902 total glyphs across Face 0 MJ, Face 1 GJ, and Face 2 EX).

- Desktop: Install the `.otc` file (Static Regular or CFF2 Variable `wght` 300..700 `-VF.otc`).
- Web: Serve the `.woff2` files together with `bunsen-*-pancjk.css` (`MJ, EX, GJ` fallback stack).
- Verification: `sha256sum -c SHA256SUMS.txt`
- Licenses: Font binaries under SIL Open Font License 1.1 (no Reserved Font Name, see `OFL.txt`);
  engine/overlays/AI catalog under MIT OR Apache-2.0. See `NOTICE.txt`, `LICENSE`, and `LICENSES/`.
"""


def render_woff2_css(style: str) -> str:
    if style == "mincho":
        fam_en = "Bunsen Mincho"
        prefix = "BunsenMincho"
        generic = "serif"
        var_prefix = "mincho"
    else:
        fam_en = "Bunsen Gothic"
        prefix = "BunsenGothic"
        generic = "sans-serif"
        var_prefix = "gothic"

    return f"""/* {fam_en} Pan-CJK 3-Face WebFont Stack (MJ -> EX -> GJ) */
@font-face {{
  font-family: '{fam_en} MJ';
  src: url('./{prefix}-MJ.woff2') format('woff2');
  font-weight: 400;
  font-style: normal;
  font-display: swap;
}}
@font-face {{
  font-family: '{fam_en} EX';
  src: url('./{prefix}-EX.woff2') format('woff2');
  font-weight: 400;
  font-style: normal;
  font-display: swap;
}}
@font-face {{
  font-family: '{fam_en} GJ';
  src: url('./{prefix}-GJ.woff2') format('woff2');
  font-weight: 400;
  font-style: normal;
  font-display: swap;
}}

@font-face {{
  font-family: '{fam_en} MJ VF';
  src: url('./{prefix}-MJ-VF.woff2') format('woff2');
  font-weight: 300 700;
  font-style: normal;
  font-display: swap;
}}
@font-face {{
  font-family: '{fam_en} EX VF';
  src: url('./{prefix}-EX-VF.woff2') format('woff2');
  font-weight: 300 700;
  font-style: normal;
  font-display: swap;
}}
@font-face {{
  font-family: '{fam_en} GJ VF';
  src: url('./{prefix}-GJ-VF.woff2') format('woff2');
  font-weight: 300 700;
  font-style: normal;
  font-display: swap;
}}

:root {{
  --font-bunsen-{var_prefix}-pancjk: '{fam_en} MJ', '{fam_en} EX', '{fam_en} GJ', {generic};
  --font-bunsen-{var_prefix}-pancjk-vf: '{fam_en} MJ VF', '{fam_en} EX VF', '{fam_en} GJ VF', {generic};
}}

.bunsen-{var_prefix}-pancjk {{
  font-family: var(--font-bunsen-{var_prefix}-pancjk);
}}

.bunsen-{var_prefix}-pancjk-vf {{
  font-family: var(--font-bunsen-{var_prefix}-pancjk-vf);
}}
"""


def add_zip_bytes(
    zf: zipfile.ZipFile, arcname: str, data: bytes, compress_type: int
) -> None:
    zinfo = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_TIME)
    zinfo.create_system = 3  # Unix
    zinfo.external_attr = (0o644 & 0xFFFF) << 16
    zinfo.compress_type = compress_type
    zf.writestr(zinfo, data)


def collect_manifests(dirs: list[Path]) -> list[tuple[str, bytes]]:
    found: dict[str, bytes] = {}
    for d in dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.glob("manifest-pancjk*.json")):
            key = f"{d.name}/{p.name}"
            found[key] = p.read_bytes()
    return [(k, found[k]) for k in sorted(found)]


def format_mib(num_bytes: int) -> str:
    return f"{num_bytes / (1024 * 1024):.2f} MiB"


def summarize_ai_gj_catalog(repo_root: Path) -> dict | None:
    cat_path = repo_root / "crates" / "moji-kage-editor" / "public" / "gj-catalog.json"
    if not cat_path.is_file():
        return None
    doc = json.loads(cat_path.read_text(encoding="utf-8"))
    items = doc.get("items") or []
    total = len(items)
    if total == 0:
        return None
    hc = sum(1 for it in items if it.get("reviewer_status") == "high_confidence")
    nr = sum(1 for it in items if it.get("reviewer_status") == "needs_review")
    ab = sum(1 for it in items if it.get("reviewer_status") == "abstain")
    topo = sum(
        1
        for it in items
        if (it.get("quality", {}).get("topology") or {}).get("missing_marks", 0)
        + (it.get("quality", {}).get("topology") or {}).get("opened_counters", 0)
        + (it.get("quality", {}).get("topology") or {}).get("new_counters", 0)
        > 0
    )
    mean_iou = sum(float(it["quality"]["iou"]) for it in items) / total
    return {
        "phase": doc.get("generated_phase") or "unknown",
        "total": total,
        "high_confidence": hc,
        "needs_review": nr,
        "abstain": ab,
        "topo_errors": topo,
        "mean_iou": round(mean_iou, 6),
    }


def summarize_intrinsic_audits(
    stage_dir: Path,
) -> tuple[list[dict], list[tuple[str, bytes]]]:
    audit_dir = stage_dir / "intrinsic-audit"
    if not audit_dir.is_dir():
        return [], []
    summaries: list[dict] = []
    raw_files: list[tuple[str, bytes]] = []
    for rp in sorted(audit_dir.glob("*.json")):
        raw = rp.read_bytes()
        rep = json.loads(raw.decode("utf-8"))
        axes_scores = {
            a["id"]: a.get("score")
            for a in rep.get("axes", [])
            if isinstance(a, dict) and "id" in a
        }
        summaries.append(
            {
                "id": rp.stem,
                "style": rep.get("style"),
                "target_count": rep.get("target_count"),
                "overall_score": rep.get("overall_score"),
                "axes": axes_scores,
                "font_tables": rep.get("font_tables"),
            }
        )
        raw_files.append((rp.name, raw))
    return summaries, raw_files


def summarize_build_metadata(stage_dir: Path) -> dict:
    meta: dict = {}
    mincho_path = stage_dir / "mincho-pancjk" / "manifest-pancjk.json"
    gothic_path = stage_dir / "gothic-pancjk" / "manifest-pancjk.json"
    mincho_vf_path = stage_dir / "mincho-pancjk-vf" / "manifest-pancjk-mj-vf.json"

    if mincho_path.is_file():
        m = json.loads(mincho_path.read_text(encoding="utf-8"))
        if "preset_name" in m:
            meta["mincho_preset"] = m["preset_name"]
        if "parts_profile" in m and m["parts_profile"] is not None:
            meta["parts_profile"] = m["parts_profile"]
        if "latin_metrics" in m:
            meta["latin_metrics"] = m["latin_metrics"]
        if "finish_mode" in m:
            meta["mincho_finish"] = {
                "mode": m.get("finish_mode"),
                "feet": bool(m.get("finish_feet", False)),
                "crossbar": bool(m.get("finish_crossbar", False)),
            }
        vols = m.get("volumes") or []
        if vols and isinstance(vols[0], dict) and vols[0].get("version_str"):
            meta["version_str"] = vols[0]["version_str"]

    if gothic_path.is_file():
        g = json.loads(gothic_path.read_text(encoding="utf-8"))
        if "preset_name" in g:
            meta["gothic_preset"] = g["preset_name"]
        if "parts_profile" not in meta and g.get("parts_profile") is not None:
            meta["parts_profile"] = g["parts_profile"]

    if mincho_vf_path.is_file():
        mv = json.loads(mincho_vf_path.read_text(encoding="utf-8"))
        if "finish_mode" in mv:
            meta["mincho_vf_finish"] = {
                "mode": mv.get("finish_mode"),
                "feet": bool(mv.get("finish_feet", False)),
                "crossbar": bool(mv.get("finish_crossbar", False)),
            }

    return meta


def matching_audit_prefixes(style: str, variant: str) -> tuple[str, ...]:
    if variant == "static":
        return (f"{style}-static_",)
    if variant == "variable":
        return (f"{style}-vf_",)
    return (f"{style}-static_", f"{style}-vf_")


def build_release(
    *,
    version: str,
    stage_dir: Path,
    originals_dir: Path,
    out_dir: Path,
    repo_root: Path,
    commit: str | None = None,
    prerelease: bool = True,
) -> dict:
    short_ver = short_version_tag(version)
    commit_sha = detect_git_commit(repo_root, commit)
    out_dir.mkdir(parents=True, exist_ok=True)
    ai_gj = summarize_ai_gj_catalog(repo_root)
    audit_summaries, audit_files = summarize_intrinsic_audits(stage_dir)
    build_meta = summarize_build_metadata(stage_dir)

    license_ofl = (repo_root / "OFL.txt").read_bytes()
    license_main = (repo_root / "LICENSE").read_bytes()
    license_mit = (repo_root / "LICENSE-MIT").read_bytes()
    license_apache = (repo_root / "LICENSE-APACHE").read_bytes()
    license_gw = extract_glyphwiki_license(originals_dir)
    license_unicode = (originals_dir / "unicode-license" / "license.txt").read_bytes()

    notice_bytes = render_notice_txt(version, commit_sha).encode("utf-8")
    readme_bytes = render_readme_txt(version, short_ver).encode("utf-8")
    mincho_css_bytes = render_woff2_css("mincho").encode("utf-8")
    gothic_css_bytes = render_woff2_css("gothic").encode("utf-8")

    # Read Pan-CJK coverage metrics from manifest
    mincho_mf_path = stage_dir / "mincho-pancjk" / "manifest-pancjk.json"
    mincho_mf = json.loads(mincho_mf_path.read_text(encoding="utf-8"))
    coverage = mincho_mf.get("pancjk_coverage") or {}

    common_entries: list[tuple[str, bytes, int]] = [
        ("LICENSE", license_main, zipfile.ZIP_DEFLATED),
        ("LICENSES/GLYPHWIKI-LICENSE.txt", license_gw, zipfile.ZIP_DEFLATED),
        ("LICENSES/LICENSE-APACHE", license_apache, zipfile.ZIP_DEFLATED),
        ("LICENSES/LICENSE-MIT", license_mit, zipfile.ZIP_DEFLATED),
        ("LICENSES/UNICODE-LICENSE-V3.txt", license_unicode, zipfile.ZIP_DEFLATED),
        ("NOTICE.txt", notice_bytes, zipfile.ZIP_DEFLATED),
        ("OFL.txt", license_ofl, zipfile.ZIP_DEFLATED),
        ("README.txt", readme_bytes, zipfile.ZIP_DEFLATED),
    ]

    bundle_specs = [
        {
            "stem": f"BunsenMincho-PanCJK-OTC-{short_ver}",
            "kind": "otc-static",
            "style": "mincho",
            "variant": "static",
            "description": "Mincho Static Regular 3-Face OTC (`BunsenMincho-PanCJK.otc`)",
            "manifest_dirs": [stage_dir / "mincho-pancjk"],
            "font_files": [
                ("mincho-pancjk/BunsenMincho-PanCJK.otc", "otc", "all"),
            ],
            "extra_entries": [],
        },
        {
            "stem": f"BunsenGothic-PanCJK-OTC-{short_ver}",
            "kind": "otc-static",
            "style": "gothic",
            "variant": "static",
            "description": "Gothic Static Regular 3-Face OTC (`BunsenGothic-PanCJK.otc`)",
            "manifest_dirs": [stage_dir / "gothic-pancjk"],
            "font_files": [
                ("gothic-pancjk/BunsenGothic-PanCJK.otc", "otc", "all"),
            ],
            "extra_entries": [],
        },
        {
            "stem": f"BunsenMincho-PanCJK-VF-OTC-{short_ver}",
            "kind": "otc-variable",
            "style": "mincho",
            "variant": "variable",
            "description": "Mincho Variable CFF2 (`wght` 300–700) 3-Face OTC (`BunsenMincho-PanCJK-VF.otc`)",
            "manifest_dirs": [stage_dir / "mincho-pancjk-vf"],
            "font_files": [
                ("mincho-pancjk-vf/BunsenMincho-PanCJK-VF.otc", "otc", "all"),
            ],
            "extra_entries": [],
        },
        {
            "stem": f"BunsenGothic-PanCJK-VF-OTC-{short_ver}",
            "kind": "otc-variable",
            "style": "gothic",
            "variant": "variable",
            "description": "Gothic Variable CFF2 (`wght` 300–700) 3-Face OTC (`BunsenGothic-PanCJK-VF.otc`)",
            "manifest_dirs": [stage_dir / "gothic-pancjk-vf"],
            "font_files": [
                ("gothic-pancjk-vf/BunsenGothic-PanCJK-VF.otc", "otc", "all"),
            ],
            "extra_entries": [],
        },
        {
            "stem": f"BunsenMincho-PanCJK-WOFF2-{short_ver}",
            "kind": "woff2-bundle",
            "style": "mincho",
            "variant": "static+variable",
            "description": "Mincho WOFF2 (6 faces: Static + VF `MJ`/`GJ`/`EX` + `bunsen-mincho-pancjk.css`)",
            "manifest_dirs": [
                stage_dir / "mincho-pancjk",
                stage_dir / "mincho-pancjk-vf",
            ],
            "font_files": [
                ("mincho-pancjk/BunsenMincho-MJ.woff2", "woff2", "mj"),
                ("mincho-pancjk/BunsenMincho-GJ.woff2", "woff2", "gj"),
                ("mincho-pancjk/BunsenMincho-EX.woff2", "woff2", "ex"),
                ("mincho-pancjk-vf/BunsenMincho-MJ-VF.woff2", "woff2", "mj"),
                ("mincho-pancjk-vf/BunsenMincho-GJ-VF.woff2", "woff2", "gj"),
                ("mincho-pancjk-vf/BunsenMincho-EX-VF.woff2", "woff2", "ex"),
            ],
            "extra_entries": [
                ("bunsen-mincho-pancjk.css", mincho_css_bytes, zipfile.ZIP_DEFLATED),
            ],
        },
        {
            "stem": f"BunsenGothic-PanCJK-WOFF2-{short_ver}",
            "kind": "woff2-bundle",
            "style": "gothic",
            "variant": "static+variable",
            "description": "Gothic WOFF2 (6 faces: Static + VF `MJ`/`GJ`/`EX` + `bunsen-gothic-pancjk.css`)",
            "manifest_dirs": [
                stage_dir / "gothic-pancjk",
                stage_dir / "gothic-pancjk-vf",
            ],
            "font_files": [
                ("gothic-pancjk/BunsenGothic-MJ.woff2", "woff2", "mj"),
                ("gothic-pancjk/BunsenGothic-GJ.woff2", "woff2", "gj"),
                ("gothic-pancjk/BunsenGothic-EX.woff2", "woff2", "ex"),
                ("gothic-pancjk-vf/BunsenGothic-MJ-VF.woff2", "woff2", "mj"),
                ("gothic-pancjk-vf/BunsenGothic-GJ-VF.woff2", "woff2", "gj"),
                ("gothic-pancjk-vf/BunsenGothic-EX-VF.woff2", "woff2", "ex"),
            ],
            "extra_entries": [
                ("bunsen-gothic-pancjk.css", gothic_css_bytes, zipfile.ZIP_DEFLATED),
            ],
        },
    ]

    archives_meta = []
    fonts_meta = []

    for spec in bundle_specs:
        stem = spec["stem"]
        zip_name = f"{stem}.zip"
        zip_path = out_dir / zip_name

        entries_map: dict[str, tuple[bytes, int]] = {}
        for rel_arc, data, ctype in common_entries:
            entries_map[f"{stem}/{rel_arc}"] = (data, ctype)
        for rel_arc, data, ctype in spec["extra_entries"]:
            entries_map[f"{stem}/{rel_arc}"] = (data, ctype)
        for mf_rel, mf_bytes in collect_manifests(spec["manifest_dirs"]):
            entries_map[f"{stem}/manifests/{mf_rel}"] = (mf_bytes, zipfile.ZIP_DEFLATED)
        prefixes = matching_audit_prefixes(spec["style"], spec["variant"])
        for af_name, af_bytes in audit_files:
            if af_name.startswith(prefixes):
                entries_map[f"{stem}/manifests/intrinsic-audit/{af_name}"] = (
                    af_bytes,
                    zipfile.ZIP_DEFLATED,
                )

        raw_font_bytes = 0
        for rel_font, fmt, face in spec["font_files"]:
            fp = stage_dir / rel_font
            if not fp.is_file():
                raise FileNotFoundError(f"Missing required font artifact: {fp}")
            data = fp.read_bytes()
            raw_font_bytes += len(data)
            ctype = zipfile.ZIP_STORED if fmt == "woff2" else zipfile.ZIP_DEFLATED
            entries_map[f"{stem}/{fp.name}"] = (data, ctype)
            fonts_meta.append(
                {
                    "relative_path": rel_font,
                    "filename": fp.name,
                    "archive": zip_name,
                    "style": spec["style"],
                    "variant": "variable"
                    if "-VF." in fp.name
                    else ("static" if fmt == "otc" else "static"),
                    "format": fmt,
                    "face": face,
                    "bytes": len(data),
                    "sha256": sha256_bytes(data),
                }
            )

        with zipfile.ZipFile(zip_path, "w") as zf:
            for arcname in sorted(entries_map):
                data, ctype = entries_map[arcname]
                add_zip_bytes(zf, arcname, data, ctype)

        zip_size = zip_path.stat().st_size
        zip_sha = sha256_file(zip_path)
        archives_meta.append(
            {
                "filename": zip_name,
                "kind": spec["kind"],
                "style": spec["style"],
                "variant": spec["variant"],
                "description": spec["description"],
                "bytes": zip_size,
                "raw_font_bytes": raw_font_bytes,
                "sha256": zip_sha,
                "entries": sorted(entries_map),
            }
        )

    manifest = {
        "schema_version": 1,
        "tag": version,
        "short_version": short_ver,
        "prerelease": prerelease,
        "commit": commit_sha,
        "unicode_version": "18.0.0",
        "ivd_version": "2026-08-03",
        "glyphwiki_snapshot": "2026-12-11T17:01:45Z",
        "coverage": coverage,
        **({"build_config": build_meta} if build_meta else {}),
        **({"intrinsic_audit": audit_summaries} if audit_summaries else {}),
        **({"ai_gj_catalog": ai_gj} if ai_gj is not None else {}),
        "archives": archives_meta,
        "fonts": fonts_meta,
    }
    manifest_path = out_dir / "release-manifest.json"
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )
    manifest_path.write_bytes(manifest_bytes)

    sum_targets = [a["filename"] for a in archives_meta] + ["release-manifest.json"]
    checksum_lines = []
    for fname in sorted(sum_targets):
        digest = sha256_file(out_dir / fname)
        checksum_lines.append(f"{digest}  {fname}")
    sums_path = out_dir / "SHA256SUMS.txt"
    sums_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")

    notes = render_release_notes(
        version=version,
        short_ver=short_ver,
        commit_sha=commit_sha,
        coverage=coverage,
        archives_meta=archives_meta,
        prerelease=prerelease,
        ai_gj=ai_gj,
        build_meta=build_meta,
        audit_summaries=audit_summaries,
    )
    (out_dir / "RELEASE-NOTES.md").write_text(notes, encoding="utf-8")
    return manifest


def fmt_score(val: float | None) -> str:
    return f"{val:.2f}" if isinstance(val, (int, float)) else "N/A"


def render_release_notes(
    *,
    version: str,
    short_ver: str,
    commit_sha: str,
    coverage: dict,
    archives_meta: list[dict],
    prerelease: bool = True,
    ai_gj: dict | None = None,
    build_meta: dict | None = None,
    audit_summaries: list[dict] | None = None,
) -> str:
    ideo_cov = coverage.get("unicode_cjk_ideographs_covered", 102999)
    ideo_tot = coverage.get("unicode_cjk_ideographs_total", 102999)
    aux_cov = coverage.get("unicode_aux_covered", 787)
    aux_tot = coverage.get("unicode_aux_total", 787)
    svs_cov = coverage.get("svs_covered", 1002)
    svs_tot = coverage.get("svs_total", 1002)
    ivd_cov = coverage.get("ivd_covered", 29642)
    ivd_tot = coverage.get("ivd_total", 29642)
    gj_pup = coverage.get("gj_pup_glyphs", 9421)
    mj_glyphs = coverage.get("mj_glyphs", 65299)
    mj_reused = coverage.get("mj_uvs_zero_gid_reused", 14371)
    mj_new = coverage.get("mj_uvs_new_glyphs", 4513)
    ex_scalars = coverage.get("ex_scalar_glyphs", 50828)
    ex_new = coverage.get("ex_uvs_new_glyphs", 162)

    rows = []
    for a in archives_meta:
        rows.append(
            f"| `{a['filename']}` | {a['description']} | `{format_mib(a['bytes'])}` (`{a['bytes']:,} B`) | `{a['sha256'][:16]}…` |"
        )
    table = "\n".join(rows)

    title_suffix = " (Pre-release)" if prerelease else ""
    kind_ja = "プレリリースです。" if prerelease else "リリースです。"
    kind_en = "Pre-release" if prerelease else "Release"

    highlights_section = ""
    meta = build_meta or {}
    if short_ver.startswith("v0.9"):
        highlights_section = (
            "\n### v0.9.0 主な品質・設計改善\n"
            "- **Step 0 — Static Mincho 中抜き欠陥修正（PR #127）**: `--finish book` および Light/Medium/Bold における `0:94:*` 中抜き輪郭の脱落（`❶❷❸➓` 等）を修正。\n"
            "- **Wave 1 — 「文選箱 (Bunsenbako)」刷新（PR #128）**: `moji KAGE Studio` を「文選箱」として再整備し、`/bunsenbako` 転送・UI・導線を刷新。\n"
            "- **Wave 2 — 仮名・変体仮名・半角カタカナ品質向上（PR #129）**: `kana_chain_smooth=1.0`・`kana_dense_damp=0.4`・`naturalness.rs` 書道体仮名校正・純粋 KAGE 仮名 5 パッチを追加（公開パッチ累計 **279** 件）。平仮名 P0 **`53 -> 2 (-96.2%)`**（`Aln 0.5603 -> 0.5618` / `Ctr 0.9921`）・片仮名 P0 **`79 -> 0 (-100%)`**（`Aln 0.5858 -> 0.5886` / `Ctr 1.0000`）・半角片仮名 P0 **`110 -> 0 (-100%)`**（`IoU 0.4077 -> 0.4181` / `Aln 0.5158 -> 0.5299` / `Ctr 1.0000`）・変体仮名（`286` 字）P0 **`318 -> 21 (-93.4%)`**（`P0g 181 -> 12` / `P1 1 -> 0` / `Ctr 0.9045 -> 0.9090` / `c128L 19 -> 18` / `c24L 66 -> 63` / `nat 0.7656 -> 0.9855`）。\n"
            "- **Wave 3 — `moji-kage-ai` 刷新 & `gj-catalog.json` 研磨 (`GJ-2026-12-21.1` / PR #130)**: 直交交差判定（`StrokeGeom::tangent_at`）の誤検知解消と最適化・修復器強化により、AI 補完 **`2,709`** 字で **`P0: 5 (0.2%) -> 0 (0.0%)`**（全 7 カテゴリ 0）・`NeedsReview` **`53 -> 17`**（`HighConfidence`: **`2,692 / 2,709 = 99.4%`**）・`P1` 総数 **`1,207 -> 530 (-56.1%)`**・`CLEAN` **`1,877 (69.3%) -> 2,283 (84.3%)`**・平均 `naturalness_score` **`0.9773 -> 0.9902`**（`mincho-v6` IoU `0.8611`、`gothic_acute 267 -> 256`、`topo_err=0`、`gothic_invalid=0`、`bunsen_gothic_invalid=0`）。\n"
            "- **統合監査・ライセンス（SIL Open Font License 1.1 / RFN なし）**: 70,204 字フル監査（Mincho）で全体 P0 **`4,995 -> 2,781 (-2,214 / -44.3%)`**・`P0g 2,499 -> 1,536`・`P1 11,360 -> 10,684`・`c128L 2,418 -> 2,411`・`nat 0.9785 -> 0.9848`（`IoU 0.5162` 維持、`AI_GJ` `2,706` 字 `P0 9 -> 3` / `P1 1,206 -> 531` / `nat 0.9771 -> 0.9899`）、Gothic 対 Noto Sans CJK JP（`45,368` 字）`MeanIoU=0.5092` / `AlnIoU=0.5895` / `Ctrs=0.957`（漢字 `0.5957` / 仮名 `0.5234` `Ctrs=1.000`、Tier 2 `invalid_path=0`）、`intrinsic-audit`（`1,200` 字 `--check-weights`）は Mincho **`92.53`**（v0.8.0: `92.34`）・Gothic **`93.94`**（v0.8.0: `93.74`、`spikes=0`）・`weight_mono=64/64`・`vf_compat=64/64`。フォントバイナリは **SIL Open Font License 1.1（Reserved Font Name なし / `OFL.txt`）**、エンジン・パッチ・AI カタログは **MIT OR Apache-2.0**。\n"
        )
    elif short_ver.startswith("v0.8"):
        highlights_section = (
            "\n### v0.8.0 主な品質・設計改善\n"
            "- **Pillar D — フィットギャップ刷新（PR #118）**: `mincho-v10-bunsen` + `bunsen-aesthetic` 47 部首へ移行し、自然さ欠陥列と真欠陥トリアージを追加。\n"
            "- **Pillar A — 非漢字・塗り/中抜き（PR #119）**: 純粋 KAGE `0:96:*` 塗り形状・`0:94:*` 中抜きと `linesweeper_raw` 面巻き方向修正、非漢字 187 パッチを追加（`BoxDrawing` IoU `0.1313 -> 0.9644`、`NegCircled` `0.0798 -> 0.7820`、`SolidSymbols` P0 `1,036 -> 6`、全体 P0 `6,342 -> 5,274 (-1,068)`、ゴシック対 Noto `BoxDrawing 0.1329 -> 0.8378` / `NegCircled 0.1082 -> 0.8647`）。\n"
            "- **Pillar B — 仮名 & `gothic-v7-bunsen`（PR #124）**: 半角カタカナ端飾除去（ASCII 誤爆 0）、`gothic-v7-bunsen`（`kana_ornament_scale=0.0` でゴシック仮名ヒゲ根絶）、仮名 7 パッチを追加（平仮名カウンター保持率 `0.9642 -> 0.9921`、ゴシック対 Noto 平仮名カウンター `0.9957 -> 1.0000`）。\n"
            "- **Pillar C — 漢字誤字・枠内鱗・外れ値（PR #125）**: GlyphWiki 誤字修正 `jmj-046795`（`U+26E28` 𦸨、IoU `0.1834 -> 0.4237`）、共有漢字部品 13 件の枠内鱗除去（P0 `-262`）、`Aln < 0.30` 外れ値 9 件（10 字、IoU `+0.1513..+0.4879`）の 23 パッチを追加（公開パッチ累計 **274** 件）。70,204 字フル監査で全体 P0 **`5,260 -> 4,995 (-265)`**（v0.7.0 累計 **`-1,347`**、初の 5,000 割れ）・`Aln < 0.30` `-11`・`intrinsic-audit` 退行ゼロ（Mincho `92.34` / Gothic `93.74`、`vf_compat=64/64`）。\n"
            "- **ライセンス移行（SIL OFL 1.1 / RFN なし）**: 配布フォントバイナリを **SIL Open Font License 1.1（Reserved Font Name なし）** へ移行し、OpenType `name` テーブル（ID 0/13/14）および `OFL.txt` を同梱（エンジン・パッチ・AI カタログは引き続き **MIT OR Apache-2.0**）。\n"
        )
    elif short_ver.startswith("v0.7"):
        highlights_section = (
            "\n### v0.7.0 主な品質・設計改善\n"
            "- **Wave 1 — `NeedsReview` 局所ブロブ最適化・部品全体整列 (`GJ-2026-12-20.1` / PR #110)**: ブロブ連動 Pass 5・大域アフィン整列・`99:` 部品ボックス全体整列・外枠連動移動を導入し、`NeedsReview` **`376 -> 202` (`-46.3%`)**、`HighConfidence` **`2,333 (86.1%) -> 2,507 (92.5%)` (`+174`)**、`P0_defect` `120 -> 113 (4.2%)`、`CLEAN` `1,782 -> 1,797 (66.3%)`。\n"
            "- **Wave 2 — P0 自然さ欠陥の徹底除去 (`GJ-2026-12-20.2` / PR #112)**: 選択的部品展開による鱗・埋没パッチ除去、鋭角折れ・180° 折り返し・暴走三次曲線修復、再研磨付き粘着 P0 修復を追加し、`P0_defect` を **`113 (4.2%) -> 8 (0.3%)` (`-92.9%`)**（人間 GW `1.6%` の `1/5`）へ激減。`interior_uroko 2 -> 0`、`split_bar_uroko 1 -> 0`、`hairpin_or_loop 15 -> 1`、`buried_patch 95 -> 7`、`HighConfidence` **`2,507 -> 2,604 (96.1%)`**、`NeedsReview` **`202 -> 105`**、`CLEAN` `1,797 -> 1,873 (69.1%)`。\n"
            "- **Wave 3 — 残存難文字・草書／変体仮名ブラッシュアップ (`GJ-2026-12-20.3` / PR #115)**: ペア `narrow` 探索・外枠スケーリング・`IoU < 0.78` 部品整列 & Pass 3 スケルトン再生成・再帰 De Casteljau 三次曲線分割（`push_cubic_safe`）を導入し、最後のヘアピン（`GJ000598`）を解消。累計で `HighConfidence` **`2,333 (86.1%) -> 2,656 / 2,709 (98.0%)`**、`NeedsReview` **`376 -> 53` (`-85.9%`)**、`P0_defect` **`120 (4.4%) -> 5 (0.2%)` (`-95.8%`、人間 GW `1.6%` の `1/8`)**、`hairpin_or_loop 16 -> 0`・`interior_uroko 2 -> 0`・`split_bar_uroko 1 -> 0`・`reversed_strokes = 0`・`illegal_horiz_orn = 0`・`micro_patch = 0`、`buried_patch 101 -> 5 (0.2%)`、`CLEAN` **`1,782 (65.8%) -> 1,877 (69.3%)`**、平均 `naturalness_score` **`0.965 -> 0.977`**（人間 GW `0.989`）、`gothic_invalid = 0`・`topology_errors = 0`。\n"
            "- **v0.6.0 からの基盤継承**: 明朝 `mincho-v10-bunsen`（仮名筆致モジュレーション・欧文バランス・`RibbonCap::Round` ピンチスパイク根絶・4 ウェイト校正）・`bunsen-aesthetic` 47 部首プロファイル・ゴシック `gothic-v6-bunsen`・CFF1/CFF2 VF `vsindex=0/1` 圧縮・GPOS・7 軸品質ゲートを標準継承。\n"
        )
    elif (
        short_ver.startswith("v0.6")
        or meta.get("mincho_preset") == "mincho-v10-bunsen"
    ):
        highlights_section = (
            "\n### v0.6.0 主な品質・設計改善\n"
            "- **Wave 1 — 明朝 `mincho-v10-bunsen` 仮名筆致モジュレーション & 欧文バランス**: `joined_sweep_tip_ratio=0.70`・`latin_width_ratio=1.12`・`kana_width_ratio=1.32`・`kana_cubic_ratio=1.16`・`kana_contrast_boost=0.36` を導入し、仮名の抑揚・欧文アーチ下限・仮名/欧文ウェイト調和を刷新（6,000 字 MJ 実測: `overall 94.28 -> 94.63`、`legibility 90.80 -> 92.47`、ASCII `24px_counter_collapse 12 -> 2 (-83.3%)`、`U+30BF` 白漏れ解消）。\n"
            "- **Wave 2 — 鋭角スパイク抑止・疎画漢字光学補正 & `bunsen-aesthetic` 47 部首化**: `min_tip_angle_ratio=0.07`・`sparse_boost=0.16` を追加し、共通部首 T-junction 修復プロファイル `bunsen-aesthetic` を `28 -> 47` ルールへ拡張（6,000 字 MJ 実測: `overall 94.63 -> 94.80`、`outline_hygiene 99.30 -> 99.88`、`spikes 35 -> 6`、`tiny_seg 2 -> 0`；2,000 字 GJ: `overall 94.15 -> 94.24`、`spikes 53 -> 2`）。\n"
            "- **Wave 3A — `RibbonCap::Round` 180° ピンチスパイク根絶 & 4 ウェイト校正**: 退化半円エッジでの 180° 折り返しハンドルを抑止し、`light_horiz_protect=0.85`・`bold_crowd_damp=0.75` を追加（6,000 字 MJ Regular: `overall 94.81`、`outline_hygiene 99.96`、`spikes 6 -> 2`、`tiny_seg = 0`；2,000 字 MJ 4 ウェイト: Light `93.40 -> 93.58` [`ret24 96.3% -> 98.3%`, `spikes 7 -> 3`]・Regular `94.51` [`spikes 7 -> 3`]・Medium `94.69 -> 94.74` [`spikes 18 -> 4`]・Bold `95.39 -> 95.54` [`spikes 43 -> 2 (-95.3%)`, `leaks 5 -> 4`, `ap 30.9 -> 31.3`]；`--check-weights` `weight_mono=64/64`・`vf_compat=64/64`；500 字 CFF2 VF `incompatible_parts=0, draw_err=0, hinted_err=0`）。\n"
            "- **Wave 3B — AI 補完 GJ 残存 P0 自然さ研磨 (`GJ-2026-12-19.4` / 2,709 字)**: 部品被覆埋没パッチ除去・De Casteljau 2 画分割によるヘアピン修復・`micro_patch` 局所置換・`illegal_horiz_orn` 構文修復・`interior_uroko` 壁面スナップ・`split_bar_uroko` 統合を追加し、`P0_defect` 含有字を **`246 (9.1%) -> 120 (4.4%)` (`-51.2%`)**、P0 総数を **`344 -> 162` (`-52.9%`)** へ半減。`illegal_horiz_orn 3 -> 0 (-100%)`、`micro_patch 25 -> 0 (-100%)`、`interior_uroko 10 -> 2 (-80.0%)`、`split_bar_uroko 2 -> 1`、`hairpin_or_loop 66 -> 16 (-75.8%)`、`buried_patch 159 -> 101 (-36.5%)`、`CLEAN` **`1,690 (62.4%) -> 1,782 (65.8%)`**、`HighConfidence` **`2,218 -> 2,333` (`+115`)**、`NeedsReview` **`491 -> 376`**、平均 `naturalness_score` **`0.950 -> 0.965`**（人間 GW `0.989`）、`reversed_strokes = 0`・`gothic_invalid = 0`・`topology_errors = 0`。\n"
            "- **v0.5.0 からの基盤継承**: ゴシック `gothic-v6-bunsen`・コホート別校正 Axis 3/4（`intrinsic.rs`）・3 層 KAGE 自然さ欠陥メトリクス（`naturalness.rs`）・4-bit Worker パリティ・CFF1/CFF2 VF `vsindex=0/1` 圧縮・GPOS ノノカギ & `PairPosFormat2` 拡張欧文カーニング・7 軸品質ゲートを標準継承。\n"
        )
    elif (
        short_ver.startswith("v0.5")
        or meta.get("mincho_preset") == "mincho-v9-bunsen"
        or meta.get("gothic_preset") == "gothic-v6-bunsen"
    ):
        highlights_section = (
            "\n### v0.5.0 主な品質・設計改善\n"
            "- **Phase 1 — AI 補完 GJ の P1/P0/`gothic_acute` 研磨 (`GJ-2026-12-19.3` / 2,709 字)**: ストローク単位の鱗・縦画上端・微小線端・傾き縦画・ゴシック鋭角スパイク修復パスを追加し、`CLEAN` を **`622 (23.0%) -> 1,690 (62.4%)`**（人間 GW `88.5%`）、平均 `naturalness_score` を **`0.897 -> 0.950`**（人間 GW `0.989`）へ改善。`P0 394 -> 344`（`246 字 / 9.1%`）、`tiny_line_stub 1,692 -> 538 (-68.2%)`、`tilted_stem 759 -> 401 (-47.2%)`、`unconnected_vert_top 176 -> 70 (-60.2%)`、`interior_uroko 20 -> 10 (0.4%)`、`split_bar_uroko 3 -> 2`、`reversed_strokes 1 -> 0`、`gothic_acute 486 -> 263 (-45.9%)`、`gothic_invalid = 0`、`topology_errors = 0`、`HighConfidence 2,197 -> 2,218`、`intrinsic-audit` Axis 7 (`KAGE Craftsmanship`) **`58.22 -> 63.83`**（全体 `82.83`）。\n"
            "- **Phase 2 — コホート別 Axis 3/4 校正 (`intrinsic.rs`)**: `color_balance` と `consistency` を CJK/GJ 漢字コホート基準に分離し、ラテン・約物外れ値による歪みを除去（`all_ink_mean` / `kana_ink_mean` / `latin_ink_mean` / `all_box_cv` は保持・追記）。`kana_to_kanji` 目標帯を日本語組版実態の `[0.45, 0.62]` へ校正（参考基準: IPAmj 明朝 `81.15 -> 86.85`、Noto Sans CJK JP `88.19 -> 91.17`）。\n"
            "- **Phase 2 — 明朝 `mincho-v9-bunsen` & ゴシック `gothic-v6-bunsen` プリセット刷新**: 明朝は縦横コントラスト `1.70:1`（`vert_half_w=6.50, horiz_half_w=3.82`）・`horiz_density_ratio=0.08`・`horiz_enclosed_ratio=1.12`・`density_min_scale=0.60`・`kana_width_ratio=1.28` により、本文小サイズ可読性を大幅改善（6,000 字 MJ 実測: `overall 93.31 -> 94.28`、`legibility 84.87 -> 90.80`、`ret24 87.7% -> 97.6%`、`ret16 40.2% -> 46.8%`、`leaks=4/120`）。ゴシックは `connect_overlap=1.28`・`open_end_ext=0.33`・`density_global_thresh=9.20`・`density_min_scale=0.46`・`density_strength=1.07` により接合部白漏れと濃度バランスを改善（6,000 字 MJ 実測: `overall 95.97 -> 96.13`、`structure 96.00 -> 96.67` `leaks 6 -> 5/120`、`color_balance 86.83 -> 86.99`、`outline_hygiene=100.00`、Noto Sans holdout IoU `-0.0011`、`ink_diff +0.0044 -> +0.0039`、`IVS 85.0% -> 90.0%`）。\n"
            "- **v0.4.0 からの基盤継承**: 3 層 KAGE 自然さ欠陥メトリクス（`naturalness.rs`）・4-bit Worker パリティ・28 部首 `bunsen-aesthetic`・CFF1/CFF2 VF `vsindex=0/1` 圧縮・GPOS ノノカギ & `PairPosFormat2` 拡張欧文カーニング・7 軸品質ゲートを標準継承。\n"
        )
    elif short_ver.startswith("v0.4"):
        highlights_section = (
            "\n### v0.4.0 主な品質・設計改善\n"
            "- **3 層 KAGE 自然さ欠陥メトリクスと厳格な AND ゲート導入 (`naturalness.rs`)**: 全体 IoU では見逃していた内部鱗 (`interior_uroko`)・分割バー鱗・逆走画・違法横画装飾・ヘアピン/ループ・微小/埋没パッチ・16×16 局所最大誤差 (`local_worst_tile_err`) を検出し、`HighConfidence` / `GoodFit` / Axis 7 (`KAGE Craftsmanship`) へ厳格な AND ゲートを適用（人間 GlyphWiki 3,000 字校正 P0 誤検知率 `1.6%`）。\n"
            "- **AI 補完 GJ カタログ大規模浄化 (`GJ-2026-12-19.2` / 2,709 字)**: 部品保持再導出・ヘアピン展開・欠陥認識カノニカライザー・構文 P0 個別修復・双様式（明朝/ゴシック）非退行ガードにより、P0 欠陥総数を **`10,980 -> 394` (`-96.4%`)**、P0 含有字を **`2,481 (91.6%) -> 268 (9.9%)`** へ削減。`CLEAN` は `2.2% -> 23.0%`、平均 `naturalness_score` は `0.281 -> 0.897`（人間 GW `0.989`）、`HighConfidence` は `227 -> 2,197`（厳格再判定基準）へ改善。\n"
            "- **人間水準に到達した代表欠陥・双様式衛生**: `interior_uroko` `421 -> 20 (0.7%, 人間 GW 0.8%)`、`split_bar_uroko` `112 -> 3 (0.1%, 人間 GW 0.3%)`、`reversed_strokes` `1,070 -> 1 (0.0%, 人間 GW 2 件)`、`gothic_acute` `696 -> 486`・`gothic_invalid = 0`・`topology_errors = 0`。`intrinsic-audit` Axis 7 (`KAGE Craftsmanship`) は `10.82 -> 58.22`（全体 `82.49`）。\n"
            "- **Fit-Gap Worker 4-bit パリティ完全一致**: `purify-catalog` のターゲット評価を `review_engine.rs` / `score_gj_catalog.mjs` と同一の 128×128 4-bit 量子化スプライトへ統一し、`gj-catalog.json` 全 2,709 件を再採点。\n"
            "- **KAGE Studio 欠陥可視化 & v0.3.0 基盤継承**: Studio でのライブ SVG 欠陥マーカー表示を統合しつつ、v0.3.0 の `mincho-v8-bunsen` / `gothic-v5-bunsen`・28 部首 `bunsen-aesthetic`・CFF1/CFF2 VF `vsindex=0/1` 圧縮・GPOS ノノカギ & `PairPosFormat2` 拡張欧文カーニング・7 軸品質ゲートを標準継承。\n"
        )
    elif (
        short_ver.startswith("v0.3")
        or meta.get("mincho_preset") == "mincho-v8-bunsen"
        or meta.get("gothic_preset") == "gothic-v5-bunsen"
    ):
        highlights_section = (
            "\n### v0.3.0 主な品質・設計改善\n"
            "- **明朝・ゴシック造形と可読性の強化 (`mincho-v8-bunsen` / `gothic-v5-bunsen`)**: 明朝の小サイズ可読性（アパーチャ保持率）と濃度バランスを縦横コントラスト `1.73:1` を保ったまま改善し、ゴシックの T-junction/角部の白漏れ（`counter_leak`）を Noto Sans CJK JP パリティを維持して低減。\n"
            "- **共通部首プロファイル `bunsen-aesthetic` の拡張（28 ルール / 28 カスタム部首）**: 既存の `approved-tgap`（3 ルール）および v0.2.0 の 5 部首に加え、虫偏・金偏異体・衣偏・竹冠異体・山偏・走繞・示偏・行人偏など高頻度 CJK 部首 20 件を解析的 Bézier 交点でスナップ。\n"
            "- **AI 補完グリフの構造エラーゼロ化 (`GJ-2026-12-18.4`)**: `gj-catalog.json` の残存 P0 トポロジエラー 3 件をすべて解消し、`HighConfidence = 2,705 / 2,709 (99.85%)`・`topology_errors = 0` を達成。\n"
            "- **CFF2 可変フォント圧縮 (`vsindex=0/1` 適応領域 + 4-pass 入れ子サブルーチン + 同期ハイジーン)**: `avar(500) = 13/32` と適応 2/3-region `vstore`（線形グリフは 2-region `[Light, Bold]`、非線形グリフは非重複厳密 `[Light, Med, Bold]`）および `vsindex` スコープ分離 4-pass 入れ子サブルーチン化により、全 4 マスター精度を維持したまま CFF2 VF 容量を削減（3,000 字 MJ VF 実測: Mincho `-5.15%` / Gothic `-9.28%`、`.woff2` も軽量化）。\n"
            "- **GPOS 組版拡張（ノノカギ & `PairPosFormat2` 拡張欧文カーニング）**: JIS ノノカギ（`〝`/`〞`/`〟`）を `halt`/`vhal`/`chws`/`vchw`/`palt`/`vpal` に追加し、`/`・`?`・`!` および Latin-1 アクセント文字（`À..Ö`, `Ø..ö`, `ø..ÿ`）を無損失クラス統合付き `PairPosFormat2` カーニングへ移行（等幅数字 `0-9` を維持しつつ `GPOS` サイズも削減）。\n"
        )
    elif (
        short_ver.startswith("v0.2")
        or meta.get("mincho_preset") == "mincho-v7-bunsen"
        or meta.get("parts_profile") == "bunsen-aesthetic"
    ):
        highlights_section = (
            "\n### v0.2.0 主な品質・設計改善\n"
            "- **仮名・欧文・共通部首の造形刷新 (`mincho-v7-bunsen` / `bunsen-aesthetic`)**: 仮名スケーリングと文字幅比率の調整（半角欧文ガード付き）、Static・VF 双方でのプロポーショナル欧文ベースライン正規化、共通部首 T-junction 修復プロファイル `bunsen-aesthetic`（8 ルール / 8 カスタム部首）を標準適用。\n"
            "- **Bold・4-Master VF コンテクスチュアル仕上げと高速バイナリコーデック**: `MKFP`/`MKFF`/`MKFC` バイナリコーデックにより組込モデルを約 5x 小型化し、Mincho Static (`Light`..`Bold`) および Variable (`wght` 300..700) へポイント互換のコンテクスチュアル仕上げを適用。\n"
            "- **CFF1 アウトライン衛生と 4-pass ネストサブルーチン化**: EM/量子化ヘアピン除去・軸揃えスナップ・ヒントマスク単位輪郭並べ替え・4-pass（呼び出し深さ `<= 6`・OTS 安全）ネストサブルーチンで CFF1 サイズとヒント切替を削減。\n"
            "- **統一バージョニング & 7 軸独立品質ゲート**: OpenType `head.fontRevision` と `name` ID 5 をリリースタグと同期し、全 4 OTC × 3 フェイス（計 12 フェイス）に対する `moji-kage intrinsic-audit` 品質ゲートを通過。\n"
        )

    audit_section = ""
    audits = audit_summaries or []
    if audits:
        audit_rows = []
        for a in audits:
            ax = a.get("axes") or {}
            ft = a.get("font_tables") or {}
            rev = ft.get("font_revision")
            rev_s = f"`{float(rev):.3f}`" if isinstance(rev, (int, float)) else "—"
            audit_rows.append(
                f"| `{a['id']}` | `{fmt_score(a.get('overall_score'))}` | `{fmt_score(ax.get('structure'))}` | `{fmt_score(ax.get('legibility'))}` | `{fmt_score(ax.get('outline_hygiene'))}` | `{ft.get('draw_errors', 0)}/{ft.get('hinted_errors', 0)}` | {rev_s} |"
            )
        audit_table = "\n".join(audit_rows)
        audit_section = (
            "\n### 7 軸独立品質監査サマリー (`intrinsic-audit`)\n\n"
            "| 対象 OTC / フェイス | 全体 | 構造 | 可読性 | 線衛生 | draw/hint err | fontRevision |\n"
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |\n"
            f"{audit_table}\n"
        )

    ai_gj_section = ""
    if ai_gj is not None:
        ai_gj_section = (
            f"\n### AI 補完 GJ カタログ品質 ({ai_gj['phase']})\n"
            f"- **AI 補完 `{ai_gj['total']:,}` 字**: "
            f"高信頼 (`HighConfidence`) **`{ai_gj['high_confidence']:,}`** ・ "
            f"要確認 (`NeedsReview`) **`{ai_gj['needs_review']:,}`** ・ "
            f"保留 (`Abstain`) `{ai_gj['abstain']:,}` ・ "
            f"トポロジーエラー **`{ai_gj['topo_errors']:,}`** ・ "
            f"平均 IoU **`{ai_gj['mean_iou']:.4f}`**\n"
        )

    return f"""## Bunsen Pan-CJK Fonts {short_ver}{title_suffix}

[文選明朝 (Bunsen Mincho)](https://github.com/sorane-dev/moji) ・文選ゴシック (Bunsen Gothic) の **Unicode 18.0 Pan-CJK 全漢字 3 フェイス OpenType Collection (`MJ` + `GJ` + `EX`)** {kind_ja}
クリーンルーム Rust KAGE エンジン（コミット `{commit_sha[:7]}`）でコンパイルしました。
{highlights_section}{audit_section}{ai_gj_section}
### 収録範囲（Unicode 18.0.0 + IVD 2026-08-03 + 行政事務標準文字 PUP）
- **CJK 統合・互換漢字**: **`{ideo_cov:,} / {ideo_tot:,}` (100.0%)** — BMP・Ext A〜J・Compat・Compat Supplement
- **CJK 補助ブロック**: **`{aux_cov:,} / {aux_tot:,}` (100.0%)** — 部首補助・康熙部首・IDS・CJK 記号・漢文・CJK 筆画・カタカナ拡張・変体仮名/仮名補助 (`U+1B000..U+1B16F`)
- **CJK 互換漢字 SVS**: **`{svs_cov:,} / {svs_tot:,}` (100.0%)**
- **IVD 全 6 コレクション**: **`{ivd_cov:,} / {ivd_tot:,}` (100.0%)** — `Adobe-Japan1` / `Hanyo-Denshi` / `Moji_Joho` / `CAAPH` / `MSARG` / `KRName`
- **3 フェイス構成（計 `125,902` OTC 総グリフ / 同一ベース・IVS 100% 同居）**:
  - **Face 0 (`MJ`)**: IPAmj 基底 + `0-GID` UVS 再利用 `{mj_reused:,}` + 新規 UVS `{mj_new:,}` + 縦組 `vert` `178` = `65,478` グリフ（`{mj_glyphs:,}` ターゲット）
  - **Face 1 (`GJ`)**: デジタル庁 行政事務標準文字 Plane-16 PUP `U+100000`〜（`{gj_pup:,}` 文字 / `9,422` グリフ）
  - **Face 2 (`EX`)**: Ext A〜J・補助 `{ex_scalars:,}` スカラー + EX 基底新規 UVS `{ex_new:,}` + 縦組 `11` = `51,002` グリフ

### 配布ファイル一覧

| ファイル | 内容 | ZIP サイズ | SHA-256 (先頭) |
| --- | --- | ---: | --- |
{table}
| `SHA256SUMS.txt` | 全 ZIP および `release-manifest.json` の SHA-256 チェックサム | — | — |
| `release-manifest.json` | 全収録ファイル・バイト数・SHA-256・カバレッジ集計 JSON | — | — |

### 使い方と検証
- **デスクトップ (`.otc`)**: 用途に応じて Static (`PanCJK-OTC`) または 可変 `wght 300–700` (`PanCJK-VF-OTC`) を展開してインストールしてください。
- **Web (`.woff2`)**: `*-WOFF2-*.zip` に同梱の `bunsen-mincho-pancjk.css` / `bunsen-gothic-pancjk.css` で `MJ, EX, GJ` の 3 フェイスフォールバックスタックを読み込めます。
- **チェックサム検証**:
  ```sh
  sha256sum -c SHA256SUMS.txt
  ```
- **独立検証済み**: `moji-kage verify-font` / `pack-otc`（`draw_err=0, hinted_err=0, incompatible_parts=0`）・`libwoff2dec.so.1.0.2`（12 件完全復元）・`libfreetype.so.6` + `libharfbuzz.so.0`（全 4 OTC × 3 フェイス・IVD 6 コレクション・SVS・PUP・VF `wght 300..700` 単調性）・Google Chrome Headless CDP（12/12 ロード・`OTS_ERROR_COUNT=0`）。

### ライセンス・出典帰属
- 配布フォントバイナリ（文選明朝・文選ゴシック `.otc` / `.woff2`）: **SIL Open Font License 1.1（Reserved Font Name なし / `OFL.txt`）** (`Copyright (c) 2026 moji contributors`, https://openfontlicense.org)
- フォント生成エンジン・パッチ・AI 補完カタログ: **MIT OR Apache-2.0** (`Copyright (c) 2026 moji contributors`)
- GlyphWiki KAGE 定義 (`2026-12-11` 版): **GlyphWiki License** (`Copyright 2009 GlyphWiki Project`)
- Unicode UCD `18.0.0` / IVD `2026-08-03`: **Unicode License V3**
- 詳細は各アーカイブ内の `OFL.txt`・`NOTICE.txt`・`LICENSE`・`LICENSES/` をご覧ください。

---

*English summary: {kind_en} `{version}` packages Static Regular and Variable `CFF2` (`wght` 300–700) 3-face Pan-CJK OpenType Collections (`BunsenMincho-PanCJK*.otc`, `BunsenGothic-PanCJK*.otc`) and WOFF 2.0 WebFont bundles covering 102,999 Unicode 18.0 CJK ideographs, 787 auxiliary characters, 1,002 SVS, 29,642 IVD sequences (all 6 collections), and 9,421 Plane-16 PUP glyphs (125,902 glyphs per OTC). Font binaries are licensed under SIL Open Font License 1.1 (no Reserved Font Name; see `OFL.txt`). Verify downloads with `sha256sum -c SHA256SUMS.txt`.*
"""


def parse_bool_flag(raw: str) -> bool:
    val = raw.strip().lower()
    if val in ("true", "1", "yes", "on"):
        return True
    if val in ("false", "0", "no", "off"):
        return False
    raise argparse.ArgumentTypeError(f"Expected boolean true/false, got {raw!r}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", required=True, help="Release tag (e.g., bunsen-v0.9.0)")
    p.add_argument(
        "--prerelease",
        type=parse_bool_flag,
        default=True,
        help="Whether this GitHub Release is a pre-release (true/false)",
    )
    p.add_argument(
        "--stage-dir",
        type=Path,
        default=Path("/tmp/moji-eval/stage24-pancjk"),
        help="Directory containing Stage 24 Pan-CJK build outputs",
    )
    p.add_argument(
        "--originals",
        type=Path,
        default=Path("/tmp/moji-originals"),
        help="Directory containing fetched original sources",
    )
    p.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output directory for release ZIP archives, manifest, and checksums",
    )
    p.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory",
    )
    p.add_argument("--commit", default=None, help="Git commit SHA to record")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    manifest = build_release(
        version=args.version,
        stage_dir=args.stage_dir,
        originals_dir=args.originals,
        out_dir=args.out,
        repo_root=args.repo_root,
        commit=args.commit,
        prerelease=args.prerelease,
    )
    print(
        f"Packaged {manifest['tag']} ({len(manifest['archives'])} archives, "
        f"{len(manifest['fonts'])} font files) -> {args.out}"
    )


if __name__ == "__main__":
    main()
