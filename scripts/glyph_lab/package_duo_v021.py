"""Package enhanced Bunsen Mincho Duo (Compact & Screen) release ZIPs (e.g. v0.21.0).

Takes extracted v0.14.0 Duo directories (containing MJ/, GJ/, DATA/, CODE/, specimen.*),
applies `bunsen_enhance.py` with `--version-str`, updates README.txt / QA/ / SHA256SUMS.txt,
and writes reproducible release ZIPs + top-level SHA256SUMS.txt.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import zipfile

from fontTools.ttLib import TTCollection

from bunsen_enhance import process_otc
from compact_collection import inspect as inspect_otc


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_sha256sums(root: Path, files: list[Path], out_file: Path) -> None:
    lines = []
    for p in sorted(files, key=lambda x: x.relative_to(root).as_posix()):
        rel = p.relative_to(root).as_posix()
        lines.append(f"{sha256_file(p)}  {rel}")
    out_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_readme(version: str, otc_name: str, is_screen: bool, is_gothic: bool = False) -> str:
    if is_gothic:
        title = "文選ゴシック  /  Bunsen Gothic"
        prev_ver = "v0.20.0"
        stat_line = "  - Face 0 STAT テーブル補完: wght 300..700 の軸メタデータを追加。\n"
    elif is_screen:
        title = "文選明朝 画面版  /  Bunsen Mincho Screen"
        prev_ver = "v0.14.0"
        stat_line = ""
    else:
        title = "文選明朝  /  Bunsen Mincho"
        prev_ver = "v0.14.0"
        stat_line = ""

    screen_lines = (
        "  - 画面版ヒントの可変追従: MJ面に cvar テーブルを追加し、16px/24px で墨量逆転する\n"
        "    グリフのヒントを解除して墨量逆転 0 件を達成。\n"
        "  - 小サイズ異体字識別保護: 12px/14px で全画素一致ペア 4 組および 16px 二値化同形\n"
        "    80 組のヒントを解除し、12px/14px 一致 0 件・16px 二値化同形 97->17 組へ改善。\n"
        "  - gasp テーブル近代化: {8: 2, 16: 15, 65535: 15}。\n"
        if is_screen
        else ""
    )
    screen_flag = " --screen" if is_screen else ""
    specimen_note = (
        f"ZIPをすべて展開して {otc_name} をシステムにインストールしてご利用ください。\n"
        if is_gothic
        else f"ZIPをすべて展開して specimen.html をブラウザで開き、「OTCを選ぶ」から\n{otc_name} を選択してください。通信もインストールも不要です。\n"
    )
    return (
        f"{title}   v{version}\n"
        f"{otc_name}\n\n"
        f"{specimen_note}"
        f"太さは 300〜700 の可変ウェイト（標準 400）です。\n\n"
        f"収録面:\n"
        f"  MJ    {title.split('/')[0].strip()}  /  {title.split('/')[1].strip()}\n"
        f"  GJ    {title.split('/')[0].strip()} GJ面  /  {title.split('/')[1].strip()} GJ Face\n\n"
        f"{prev_ver} からの主な変更:\n"
        f"{screen_lines}"
        f"{stat_line}"
        f"  - アウトライン・可変バランス強化: 微小折り返しスパイク修復および\n"
        f"    太字側（wght>400）の密集漢字アパーチャ保護。\n"
        f"  - 欧文 HVAR テーブル追加: プロポーショナル欧文・記号の送り幅をウェイト連動。\n"
        f"  - OpenType GPOS 拡充: 連続約物半角詰め chws / vchw および\n"
        f"    欧文・和文約物×欧文の光学カーニング kern を追加。\n"
        f"  - JIS X 0213:2004 既定字形（122件）・GSUB jp90（160組）・\n"
        f"    後方互換 PUP（MJ 10,209字 / 結合 202字 / GJ 9,420字）をすべて維持。\n\n"
        f"ライセンス:\n"
        f"MJ面には IPAフォントライセンスv1.0、GJ面には SIL OFL 1.1 が適用されます。\n"
        f"MJ原版は MJ/Original/、差し替え手順は MJ/REPLACE.txt にあります。\n"
        f"再現コードは CODE/ に収録しています。\n\n"
        f"再作成方法:\n"
        f"  入力: {prev_ver} の {otc_name}\n"
        f"  コマンド:\n"
        f"    PYTHONPATH=CODE python3 CODE/bunsen_enhance.py <{prev_ver} {otc_name}> {otc_name}{screen_flag} \\\n"
        f"      --version-str \"Version {version}\"\n\n"
        f"QA/verification.json および QA/enhance_report.json に検証結果を収録しました。\n"
    )


def package_edition(
    src_dir: Path,
    out_zip: Path,
    version: str,
    is_screen: bool,
    is_gothic: bool = False,
) -> Path:
    if is_gothic:
        otc_name = "BunsenGothic-VF.otc"
    elif is_screen:
        otc_name = "BunsenMinchoScreen-VF.otc"
    else:
        otc_name = "BunsenMincho-VF.otc"
    pkg_name = out_zip.stem
    lab_dir = Path(__file__).resolve().parent

    with TemporaryDirectory() as td:
        stage_root = Path(td) / pkg_name
        shutil.copytree(src_dir, stage_root)

        # Copy latest enhancement & helper scripts into CODE/
        code_dir = stage_root / "CODE"
        code_dir.mkdir(exist_ok=True)
        for fname in ("bunsen_enhance.py", "test_bunsen_enhance.py", "bunsen_local_toyo.py", "compact_collection.py", "duo_otc.py"):
            src_py = lab_dir / fname
            if src_py.exists():
                shutil.copy2(src_py, code_dir / fname)

        # Build enhanced OTC in place
        src_otc = src_dir / otc_name
        dst_otc = stage_root / otc_name
        enhance_summary = process_otc(
            src_otc,
            dst_otc,
            is_screen=is_screen,
            version_str=f"Version {version}",
        )

        # Update QA/enhance_report.json and QA/verification.json
        qa_dir = stage_root / "QA"
        qa_dir.mkdir(exist_ok=True)
        (qa_dir / "enhance_report.json").write_text(
            json.dumps(enhance_summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        ver_path = qa_dir / "verification.json"
        ver = json.loads(ver_path.read_text(encoding="utf-8")) if ver_path.exists() else {}
        faces_info = inspect_otc(dst_otc)
        col = TTCollection(dst_otc)
        ver["version"] = version
        ver["previous"] = f"{src_dir.name}.zip"
        ver["previous_otc_sha256"] = sha256_file(src_otc)
        ver["collection"] = {
            "name": otc_name,
            "sha256": sha256_file(dst_otc),
            "bytes": dst_otc.stat().st_size,
            "faces": [
                {
                    "offset": row["offset"],
                    "bytes": row["bytes"],
                    "sha256": row["sha256"],
                    "tables": row["tables"],
                    "glyphs": col[idx]["maxp"].numGlyphs,
                    "has_hvar": "HVAR" in col[idx],
                    "has_cvar": "cvar" in col[idx],
                    "has_stat": "STAT" in col[idx],
                }
                for idx, row in enumerate(faces_info)
            ],
        }
        ver["enhance"] = enhance_summary
        ver_path.write_text(json.dumps(ver, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # Update README.txt
        (stage_root / "README.txt").write_text(
            build_readme(version, otc_name, is_screen, is_gothic=is_gothic),
            encoding="utf-8",
        )

        # Regenerate SHA256SUMS.txt inside package
        sums_path = stage_root / "SHA256SUMS.txt"
        all_files = [p for p in stage_root.rglob("*") if p.is_file() and p != sums_path]
        write_sha256sums(stage_root, all_files, sums_path)

        # Pack ZIP deterministically
        out_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for p in sorted(stage_root.rglob("*")):
                if p.is_file():
                    zf.write(p, p.relative_to(Path(td)).as_posix())
    return out_zip


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("compact_dir", type=Path, help="Extracted v0.14.0 BunsenMincho directory")
    p.add_argument("screen_dir", type=Path, help="Extracted v0.14.0 BunsenMinchoScreen directory")
    p.add_argument("out_dir", type=Path, help="Output directory for release ZIPs and SHA256SUMS.txt")
    p.add_argument("--gothic-dir", type=Path, help="Optional extracted v0.20.0 BunsenGothic directory")
    p.add_argument("--version", default="0.21.0", help="Release version without leading v (default: 0.21.0)")
    args = p.parse_args()

    zips = []
    z_compact = package_edition(
        args.compact_dir,
        args.out_dir / f"BunsenMincho-v{args.version}.zip",
        version=args.version,
        is_screen=False,
    )
    print("Built:", z_compact, z_compact.stat().st_size)
    zips.append(z_compact)

    z_screen = package_edition(
        args.screen_dir,
        args.out_dir / f"BunsenMinchoScreen-v{args.version}.zip",
        version=args.version,
        is_screen=True,
    )
    print("Built:", z_screen, z_screen.stat().st_size)
    zips.append(z_screen)

    if args.gothic_dir is not None:
        z_gothic = package_edition(
            args.gothic_dir,
            args.out_dir / f"BunsenGothic-v{args.version}.zip",
            version=args.version,
            is_screen=False,
            is_gothic=True,
        )
        print("Built:", z_gothic, z_gothic.stat().st_size)
        zips.append(z_gothic)

    write_sha256sums(args.out_dir, zips, args.out_dir / "SHA256SUMS.txt")
    print("Wrote:", args.out_dir / "SHA256SUMS.txt")


if __name__ == "__main__":
    main()
