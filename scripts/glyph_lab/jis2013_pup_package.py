"""Package the four verified v0.14.0 Bunsen variable OTCs into release ZIPs.

Uses the verified v0.13.0 release archives as upstream inputs for original font
programs, per-face source maps, FreeType viewer notices, and licenses, then
bundles the v0.14.0 OTCs, data tables, rebuild script, and verification report.
"""

from __future__ import annotations

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from bunsen_jis2013_pup import (
    DEFAULT_OVERRIDES_PATH,
    DEFAULT_PUP_PATH,
    EDITIONS,
    MAX_OTC_BYTES,
    PREV_VERSION,
    VERSION,
    Edition,
)
from duo_otc import digest, install, require
from family_package import zip_bundle

LAB = Path(__file__).resolve().parent
RELEASES = "https://github.com/sorane-dev/moji/releases/download/bunsen-v"


def stem_of(edition: Edition) -> str:
    return edition.filename.removesuffix("-VF.otc")


def v013_zip_path(zips_dir: Path, edition: Edition) -> Path:
    return zips_dir / f"{stem_of(edition)}-v{PREV_VERSION}.zip"


def validate_inputs(
    zips_dir: Path,
    fonts_dir: Path,
    report_path: Path,
) -> dict:
    data = json.loads(report_path.read_text(encoding="utf-8"))
    require(data["version"] == VERSION, f"report version {data['version']} != {VERSION}")
    require(len(data["collections"]) == len(EDITIONS), "collection count mismatch")
    by_name = {c["name"]: c for c in data["collections"]}

    for e in EDITIONS:
        zpath = v013_zip_path(zips_dir, e)
        require(zpath.exists(), f"missing v0.13.0 archive: {zpath}")
        stem = stem_of(e)
        with ZipFile(zpath) as z:
            otc_member = f"{stem}-v{PREV_VERSION}/{e.filename}"
            require(otc_member in z.namelist(), f"missing {otc_member} in {zpath.name}")
            old_sha = sha256(z.read(otc_member)).hexdigest()
            require(old_sha == e.source_sha, f"wrong v0.13.0 OTC SHA-256 in {zpath.name}")

        fpath = fonts_dir / e.filename
        require(fpath.exists(), f"missing v0.14.0 OTC: {fpath}")
        size = fpath.stat().st_size
        require(size <= MAX_OTC_BYTES, f"{e.filename} exceeds {MAX_OTC_BYTES} bytes: {size}")
        actual_sha = digest(fpath)
        col = by_name[e.filename]
        require(
            col["sha256"] == actual_sha and col["bytes"] == size,
            f"stale report entry for {e.filename}",
        )
        require(len(col["faces"]) == len(e.groups), f"face count mismatch for {e.filename}")
        for face in col["faces"]:
            require(
                face.get("ots") is True
                and face.get("fontconfig") is True
                and face.get("selectionChecks") == 10,
                f"unverified face in {e.filename}: {face.get('family')}",
            )
        if not e.is_duo:
            mono = col["faces"][1]["monotonicCheck"]
            require(
                mono["checked"] == 202 and mono["nonMonotonic"] == 0,
                f"monotonic check failed for {e.filename}: {mono}",
            )
    return data


def update_specimen_html(old_html: str, reports_by_name: dict[str, dict]) -> bytes:
    matches = re.findall(r"^const catalog=(.+);$", old_html, re.MULTILINE)
    require(len(matches) == 1, "unexpected specimen.html catalog format")
    catalog = json.loads(matches[0])
    for e in EDITIONS:
        base = catalog.get(e.source_sha)
        require(
            base is not None and base.get("name") == e.filename,
            f"missing v0.13.0 catalog entry for {e.filename}",
        )
        r = reports_by_name[e.filename]
        catalog[r["sha256"]] = {
            **base,
            "version": VERSION,
            "name": e.filename,
            "bytes": r["bytes"],
            "faces": [face["sha256"] for face in r["faces"]],
        }
    updated = re.sub(
        r"^const catalog=.+;$",
        lambda _m: f"const catalog={json.dumps(catalog, separators=(',', ':'))};",
        old_html,
        count=1,
        flags=re.MULTILINE,
    )
    return updated.encode("utf-8")


def v014_notice_header(edition: Edition, group: str | None) -> str:
    label = edition.family(group) if group else edition.english
    if edition.is_duo:
        if group == "MJ":
            detail = (
                "Applied 122 JIS X 0213:2004 default glyph overrides (all IVS sequences preserved),\n"
                "added OpenType GSUB jp90 (160 substitutions), mapped 10,209 backward-compatible MJ PUP\n"
                "codepoints (U+101000..U+104295) and 202 combining PUP codepoints (U+10022A..U+1002F3,\n"
                "reusing existing GSUB ccmp ligature GIDs; 0 new glyphs).\n"
                "All other tables, outlines, hints, and variable font data are unchanged from v0.13.0."
            )
        else:
            detail = (
                "Updated version metadata only (0.13.0 -> 0.14.0).\n"
                "All other tables, outlines, hints, and variable font data are unchanged from v0.13.0."
            )
    else:
        detail = (
            "Face 0 (MJ): applied 122 JIS X 0213:2004 default glyph overrides (all IVS/SVS preserved),\n"
            "added OpenType GSUB jp90 (160 substitutions), and mapped 10,209 backward-compatible MJ PUP\n"
            "codepoints (U+101000..U+104295; 0 new glyphs).\n"
            "Face 1 (GJ): appended 202 native 4096-UPEM variable quadratic combining PUP glyphs\n"
            "(U+10022A..U+1002F3; 9,422 -> 9,624 glyphs), composed strictly from KAGE MJ's own OFL\n"
            "glyf+gvar outlines with IUP delta expansion and wght=700 clearance verification.\n"
            "Face 2 (EX): updated version metadata only (0.13.0 -> 0.14.0).\n"
            "All untouched tables and font data are unchanged from v0.13.0."
        )
    return (
        f"{label} v{VERSION}\n"
        f"Copyright (c) 2026 moji contributors.\n"
        f"{detail}\n"
        f"The enclosed font terms remain in effect.\n\n"
        f"Previous release notice\n"
    )


def collect_upstream_files(z: ZipFile, edition: Edition) -> dict[str, bytes]:
    stem = stem_of(edition)
    prefix = f"{stem}-v{PREV_VERSION}/"
    skip = {
        edition.filename,
        "README.txt",
        "SHA256SUMS.txt",
        "specimen.html",
        "QA/verification.json",
        "QA/pango.json",
        "bunsen_families.py",
        "compact_collection.py",
        "duo_otc.py",
    }
    files: dict[str, bytes] = {}
    for name in z.namelist():
        if not name.startswith(prefix):
            continue
        rel = name.removeprefix(prefix)
        if not rel or rel.endswith("/") or rel in skip:
            continue
        files[rel] = z.read(name)

    required = (
        [
            "CODE/viewer/NOTICE.txt",
            "HINTING.md",
            f"samples/screen-variants-v{PREV_VERSION}.json",
            "specimen.png",
            "MJ/IPA_Font_License_Agreement_v1.0.txt",
            "MJ/Original/ipamjm00601.zip",
            "MJ/Moji_Joho.tsv",
            "MJ/REPLACE.txt",
            "MJ/UNICODE-LICENSE-V3.txt",
            "MJ/sources.tsv",
            "MJ/NOTICE.txt",
            "GJ/OFL.txt",
            "GJ/sources.tsv",
            "GJ/NOTICE.txt",
        ]
        if edition.is_duo
        else [
            "CODE/viewer/NOTICE.txt",
            "HINTING.md",
            f"samples/screen-variants-v{PREV_VERSION}.json",
            "specimen.png",
            "OFL.txt",
            "sources.tsv",
            "NOTICE.txt",
        ]
    )
    missing = [p for p in required if p not in files]
    require(not missing, f"missing expected upstream files in {z.filename}: {missing}")

    if edition.is_duo:
        for group in ("MJ", "GJ"):
            key = f"{group}/NOTICE.txt"
            files[key] = v014_notice_header(edition, group).encode("utf-8") + files[key]
    else:
        files["NOTICE.txt"] = v014_notice_header(edition, None).encode("utf-8") + files["NOTICE.txt"]

    return files


def readme_text(edition: Edition) -> bytes:
    stem = stem_of(edition)
    faces = "\n".join(
        f"  {g}    {edition.family(g, True)}  /  {edition.family(g)}"
        for g in edition.groups
    )
    if edition.is_duo:
        comb_note = (
            "  - 結合文字後方互換 PUP 202字（U+10022A..U+1002F3）: MJ面の既存 GSUB ccmp 合字 GID へ\n"
            "    マッピング（新規グリフ 0）。"
        )
        lic_note = (
            "MJ面には IPAフォントライセンスv1.0、GJ面には SIL OFL 1.1 が適用されます。\n"
            "MJ原版は MJ/Original/ipamjm00601.zip、差し替え手順は MJ/REPLACE.txt にあります。"
        )
    else:
        comb_note = (
            "  - 結合文字後方互換 PUP 202字（U+10022A..U+1002F3）: GJ面（9,422 -> 9,624グリフ）に\n"
            "    KAGE MJ面自身の OFL glyf+gvar 輪郭から IUP展開・wght=700離隔調整済みで合成。"
        )
        lic_note = "全3面に SIL Open Font License 1.1 が適用されます（OFL.txt / LICENSES/ 参照）。"

    return f"""{edition.label}  /  {edition.english}   v{VERSION}
{edition.filename}

ZIPをすべて展開して specimen.html をブラウザで開き、「OTCを選ぶ」から
{edition.filename} を選択してください。通信もインストールも不要です。
太さは 300〜700 の可変ウェイト（標準 400）です。

収録面:
{faces}

v{PREV_VERSION} からの主な変更:
  - JIS X 0213:2004 既定字形へ統一（122件差し替え、旧既定字形を含む全 IVS/SVS を保持）。
  - OpenType GSUB jp90（160組）を追加（CSS font-variant-east-asian: jis90 等で JIS90 字形へ切替）。
  - 後方互換 PUP 対応（公式確認済み全件）:
    - GJ 暫定私用コード 9,420字（2026年3月24日告示の追加登記統一文字 245字を含む、v{PREV_VERSION} から継続）。
    - MJ 後方互換 PUP 10,209字（U+101000..U+104295、MJ面に既存 GID 共有で収録・新規グリフ 0）。
{comb_note}
  - 当用フォント Ver.1.001 追加実装対象（IVS 68字）および予備文字の後方互換 PUP は
    公開一次資料上で未確認（mji.00602.csv にも PUP 列なし）のため未割当とし、IVS で保持します。

ライセンス:
{lic_note}
プログラムのライセンスは CODE/、見本の FreeType 表示は CODE/viewer/ を参照してください。

再作成方法:
  入力: {RELEASES}{PREV_VERSION}/{stem}-v{PREV_VERSION}.zip 内の {edition.filename}
  SHA-256 ({edition.filename} v{PREV_VERSION}): {edition.source_sha}
  コマンド:
    python bunsen_jis2013_pup.py <v0.13.0 OTC dir> rebuilt \\
      --overrides DATA/jisx0213-default-overrides.json \\
      --pup DATA/backward-compat-pup.json

QA/verification.json に検証結果（OTS / HarfBuzz / Fontconfig / FreeType / Pango）を収録しました。
""".encode("utf-8")


def package_all(
    zips_dir: Path,
    fonts_dir: Path,
    report_path: Path,
    output_dir: Path,
) -> None:
    report = validate_inputs(zips_dir, fonts_dir, report_path)
    reports_by_name = {c["name"]: c for c in report["collections"]}
    output_dir.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=output_dir) as tmp:
        stage = Path(tmp)
        for e in EDITIONS:
            stem = stem_of(e)
            with ZipFile(v013_zip_path(zips_dir, e)) as z:
                files = collect_upstream_files(z, e)
                old_html = z.read(f"{stem}-v{PREV_VERSION}/specimen.html").decode("utf-8")
            qa = {
                "version": VERSION,
                "previous": f"{stem}-v{PREV_VERSION}.zip",
                "previous_otc_sha256": e.source_sha,
                "weights": report["weights"],
                "defaultOverrideCount": report["defaultOverrideCount"],
                "jp90Count": report["jp90Count"],
                "mjPupCount": report["mjPupCount"],
                "combiningPupCount": report["combiningPupCount"],
                "pangoFallback": report["pangoFallback"].get(e.english),
                "collection": reports_by_name[e.filename],
            }
            files.update(
                {
                    e.filename: fonts_dir / e.filename,
                    "README.txt": readme_text(e),
                    "specimen.html": update_specimen_html(old_html, reports_by_name),
                    "DATA/jisx0213-default-overrides.json": DEFAULT_OVERRIDES_PATH,
                    "DATA/backward-compat-pup.json": DEFAULT_PUP_PATH,
                    "QA/verification.json": (
                        json.dumps(qa, ensure_ascii=False, indent=2) + "\n"
                    ).encode("utf-8"),
                    "compact_collection.py": LAB / "compact_collection.py",
                    "duo_otc.py": LAB / "duo_otc.py",
                    "bunsen_jis2013_pup.py": LAB / "bunsen_jis2013_pup.py",
                }
            )
            zip_bundle(stage / f"{stem}-v{VERSION}.zip", files)

        checks = "".join(
            f"{digest(p)}  {p.name}\n" for p in sorted(stage.glob("*.zip"))
        )
        (stage / "SHA256SUMS.txt").write_text(checks, encoding="ascii")
        for item in stage.iterdir():
            target = output_dir / item.name
            require(
                not target.exists() or digest(target) == digest(item),
                f"refusing to replace {target}",
            )
        for item in sorted(stage.iterdir()):
            install(item, output_dir / item.name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v013_zips", type=Path, help="directory containing the four v0.13.0 ZIPs")
    parser.add_argument("v014_fonts", type=Path, help="directory containing the four v0.14.0 OTCs")
    parser.add_argument("report", type=Path, help="jis2013-pup-v0.14.0.json path")
    parser.add_argument("output", type=Path, help="destination directory for v0.14.0 ZIPs")
    args = parser.parse_args()
    package_all(args.v013_zips, args.v014_fonts, args.report, args.output)


if __name__ == "__main__":
    main()
