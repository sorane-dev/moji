#!/usr/bin/env python3
"""Package BunsenGothic-VF.otc (v0.99.0 / v1.0.0) with IPA Font License v1.0 & SIL OFL 1.1
compliance files, originals, REPLACE.txt, sources.tsv, and SHA256SUMS.txt.
"""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from fontTools.ttLib import TTFont


def sha256_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--proto", type=Path, default=Path("work/bunsen-gothic-proto"))
    p.add_argument("--v099", type=Path, default=Path("work/bunsen-gothic-v020"))
    p.add_argument("--version", default="0.20.0")
    args = p.parse_args()

    t0 = time.time()
    otc = args.v099 / "BunsenGothic-VF.otc"
    mj_ttf = args.v099 / f"BunsenGothic-MJ-v{args.version}-VF.ttf"
    dist = args.v099 / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    stage = dist / f"BunsenGothic-v{args.version}"
    if stage.exists():
        shutil.rmtree(stage)
    (stage / "MJ/Original").mkdir(parents=True)
    (stage / "GJ/LICENSES").mkdir(parents=True)

    shutil.copy2(otc, stage / "BunsenGothic-VF.otc")

    # MJ (IPA Font License v1.0)
    shutil.copy2(args.proto / "sources/ipamj/IPA_Font_License_Agreement_v1.0.txt", stage / "MJ/IPA_Font_License_Agreement_v1.0.txt")
    shutil.copy2(args.proto / "sources/ipamj-reference-font/ipamjm00601.zip", stage / "MJ/Original/ipamjm00601.zip")
    shutil.copy2(args.proto / "sources/IPAexfont00401.zip", stage / "MJ/Original/IPAexfont00401.zip")

    (stage / "MJ/REPLACE.txt").write_text(
        f"Bunsen Gothic v{args.version} MJ (Face 0) は IPAmj明朝 Ver.006.01 および IPAexゴシック Ver.004.01 の派生プログラムです。\n"
        "IPAフォントライセンス v1.0 第3条に基づき、Original/ に原版アーカイブを同梱しています。\n"
        "原版フォントに戻す場合は Original/ipamjm00601.zip または Original/IPAexfont00401.zip を展開してご利用ください。\n",
        encoding="utf-8",
    )
    (stage / "MJ/NOTICE.txt").write_text(
        f"Bunsen Gothic v{args.version} MJ (Face 0)\n"
        "License: IPA Font License Agreement v1.0 (see IPA_Font_License_Agreement_v1.0.txt)\n"
        "Composition (61,360 glyphs, 0 KAGE fallbacks):\n"
        "  - Tier 1 (11,631 glyphs): IPAex Gothic Ver.004.01\n"
        "  - Tier 2 (49,718 glyphs): Style-transferred from IPAmj Mincho Ver.006.01\n"
        "  - JIS X 0213:2004 default overrides: 122 / GSUB jp90: 160 pairs\n"
        "  - Backward-compatible PUP: MJ 10,209 + Combining 202 (via GSUB ccmp)\n",
        encoding="utf-8",
    )

    cls_data = json.loads((args.proto / "classification.json").read_text())
    mj_tt = TTFont(mj_ttf, lazy=True)
    cm = mj_tt.getBestCmap() or {}
    in_f0 = set(cm.values())
    tsv_lines = ["gid\tname\ttier\tcodes"]
    for r in cls_data["rows"]:
        gname = r["name"]
        if r["tier"] in ("notdef", "space"):
            tier = r["tier"]
        elif r["tier"].startswith("tier1_"):
            tier = "tier1_ipaex"
        else:
            tier = "tier2_ipamj_gothic"
        seqs = r.get("seqs") or ([r["seq"]] if "seq" in r else [])
        cstr = ",".join("+".join(f"U+{c:04X}" for c in s) for s in seqs)
        tsv_lines.append(f"{r['gid']}\t{gname}\t{tier}\t{cstr}")
    (stage / "MJ/sources.tsv").write_text("\n".join(tsv_lines) + "\n", encoding="utf-8")

    # GJ (SIL OFL 1.1)
    kg_dir = args.proto / "sources/kage-gothic/BunsenKAGEGothic-v0.14.0"
    shutil.copy2(kg_dir / "OFL.txt", stage / "GJ/OFL.txt")
    shutil.copy2(kg_dir / "NOTICE.txt", stage / "GJ/NOTICE.txt")
    for lf in (kg_dir / "LICENSES").glob("*"):
        shutil.copy2(lf, stage / "GJ/LICENSES" / lf.name)

    (stage / "README.txt").write_text(
        f"文選ゴシック (Bunsen Gothic) v{args.version} 可変OTC パッケージ\n\n"
        "収録フェイス (BunsenGothic-VF.otc):\n"
        "  - Face 0: 文選ゴシック / Bunsen Gothic (61,360字 / IPAフォントライセンス v1.0)\n"
        "      IPAexゴシック + IPAmj明朝スタイル変換 (KAGEフォールバック 0件)\n"
        "      JIS X 0213:2004 既定字形 + GSUB jp90 (160組) + 後方互換PUP (MJ 10,209 + 結合 202)\n"
        "  - Face 1: 文選ゴシック GJ面 / Bunsen Gothic GJ Face (9,624字 / SIL OFL 1.1)\n"
        "      行政事務標準文字 GJ 9,420字 + 結合PUP 202字\n\n"
        "各面のライセンスは MJ/ および GJ/ ディレクトリをご参照ください。\n",
        encoding="utf-8",
    )

    sums = []
    for fpath in sorted(stage.rglob("*")):
        if fpath.is_file():
            sums.append(f"{sha256_file(fpath)}  {fpath.relative_to(stage)}")
    (stage / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")

    zip_path = dist / f"BunsenGothic-v{args.version}.zip"
    with ZipFile(zip_path, "w", compression=ZIP_DEFLATED, compresslevel=6) as zf:
        for fpath in sorted(stage.rglob("*")):
            if fpath.is_file():
                zf.write(fpath, fpath.relative_to(dist))

    # Also package review_site as a portable ZIP
    review_dir = args.v099 / "review_site"
    review_zip = dist / f"BunsenGothic-v{args.version}-review-site.zip"
    if review_dir.exists():
        with ZipFile(review_zip, "w", compression=ZIP_DEFLATED, compresslevel=6) as zf:
            for fpath in sorted(review_dir.rglob("*")):
                if fpath.is_file():
                    zf.write(fpath, Path(f"BunsenGothic-v{args.version}-review") / fpath.relative_to(review_dir))
        print(f"Packaged {review_zip} ({review_zip.stat().st_size:,} bytes)")

    print(f"Packaged {zip_path} ({zip_path.stat().st_size:,} bytes) in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
