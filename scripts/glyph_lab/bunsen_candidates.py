"""Build the Mincho RC and the fixed Gothic proof from the two preview.1 ZIPs."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import bunsen_preview as previous
from bunsen_gothic import static_proof as gothic
from compact_collection import combine, inspect
from duo_otc import digest, require
from fontTools.ttLib import TTFont
from probe_bunsen_024 import KANA, PUP, check_layout, harfbuzz, shape

EDITIONS = {
    "Mincho": previous.Edition("1.0.0-rc.1", 1.0),
    "Gothic": previous.Edition("0.25.0-preview.2", 0.25),
}
ARCHIVES = {
    "Mincho": "b02dfff33d80e77be94f2c0bb75f50cb422f1277ff6d3a816c2d20ad487682e0",
    "Gothic": "36cce999e9884508076a3cf7f02e99e1be2f20af1956aaa0da69f4bd4caf0054",
}
FACES = gothic.FACES


def donor(files, index):
    if index == 0:
        return gothic.ipaex(files["MJ/Original/IPAexfont00401.zip"])
    return nullcontext()


def unpack(published, folder, kind):
    stem = f"Bunsen{kind}Preview-v{previous.VERSION}"
    archive = published / f"{stem}.zip"
    require(digest(archive) == ARCHIVES[kind], f"Unexpected {archive.name}")
    with ZipFile(archive) as z:
        files = {p.removeprefix(stem + "/"): z.read(p) for p in z.namelist()}
    require(files.pop("SHA256SUMS.txt") == previous.checksums(files), "Invalid package")
    old = json.loads(files.pop("QA/preview.json"))
    source = folder / old["name"]
    source.write_bytes(files.pop(source.name))
    require(digest(source) == old["sha256"], "Unexpected input font")
    return source, files


def build(source, folder, kind, files):
    """Write the actual OTC once. Keep the original family names for document tests."""
    edition = EDITIONS[kind]
    target = folder / source.name.replace("Preview-", "-")
    parts, changes = [], []
    for index, face in enumerate(FACES):
        part = target.with_suffix(f".{index}.ttf")
        edits = {}
        with TTFont(
            source,
            fontNumber=index,
            lazy=True,
            recalcTimestamp=False,
            recalcBBoxes=False,
        ) as font:
            previous.stamp(font, index, kind=kind, edition=edition)
            if kind == "Gothic":
                edits = gothic.ledger(face, files[f"{face}/sources.tsv"])
                with donor(files, index) as teacher:
                    gothic.apply(font, edits, teacher)
            font.save(part)
        parts.append(part)
        changes.append(edits)
    combine(parts, target)
    print(target.name, target.stat().st_size, digest(target), flush=True)
    return target, changes


def check_identity(original, saved, kind, index):
    """Only the revision, checksum adjustment and timestamp can change in head."""
    before, after = original.reader["head"], saved.reader["head"]
    require(
        before[:4] + before[12:28] + before[36:]
        == after[:4] + after[12:28] + after[36:],
        "Unexpected head change",
    )
    edition = EDITIONS[kind]
    english, japanese, ps = edition.names(kind, index)
    for name in saved["name"].names:
        family = japanese if (name.platformID, name.langID) == (3, 0x411) else english
        if name.platformID == 1 and kind == "Gothic" and index == 0:
            family += " MJ"
        wanted = {
            1: family,
            3: f"{edition.version};MOJI;{ps}-Regular",
            4: family + " Regular",
            5: f"Version {edition.version}",
            6: ps + "-Regular",
            16: family,
            25: ps,
        }.get(name.nameID)
        if wanted is not None:
            require(name.toUnicode() == wanted, f"Incorrect name ID {name.nameID}")
    return previous.check_face(saved, kind, index, edition)


def validate(source, target, kind, changes, files):
    checks = {}
    for index, (face, edits) in enumerate(zip(FACES, changes, strict=True)):
        with (
            TTFont(source, fontNumber=index, lazy=True) as original,
            TTFont(target, fontNumber=index, lazy=True, checkChecksums=2) as saved,
        ):
            tags = set(original.reader.keys())
            require(set(saved.reader.keys()) == tags, "Table inventory changed")
            changed = {t for t in tags if original.reader[t] != saved.reader[t]}
            allowed = {"head", "name"}
            if kind == "Gothic" and edits:
                with donor(files, index) as teacher:
                    gothic.verify(original, saved, edits, teacher)
                allowed.update(("glyf", "loca", "hmtx", "vmtx", "maxp"))
            require({"head", "name"} <= changed <= allowed, f"Changed tables {changed}")
            count = check_identity(original, saved, kind, index)
        mapping = check_layout(source, target, index, set(), set(), redrawn=edits)
        if index == 0:
            previous.registry(files["MJ/Moji_Joho.tsv"], mapping)
        checks[face] = {
            "glyphs": count,
            "inputs": len(mapping),
            "changed_tables": sorted(changed),
            "redrawn": len(edits),
            "rounds": dict(sorted(Counter(e.stage for e in edits.values()).items())),
        }
    if kind == "Mincho":
        vf = harfbuzz(target)
        for w in range(300, 701):
            vf.set_variations({"wght": w})
            for vertical in (False, True):
                require(
                    shape(vf, KANA, vertical) == shape(vf, PUP, vertical),
                    f"Kana mismatch at {w}",
                )
    else:
        require(target.stat().st_size <= 35_000_000, "Gothic OTC exceeds 35 MB")
        for face, rounds in (
            ("MJ", {1: 256, 2: 47, 3: 11, 4: 106}),
            ("GJ", {2: 69, 3: 16, 5: 349, 6: 155, 7: 203, 8: 72, 9: 4379, 10: 34}),
        ):
            require(checks[face]["rounds"] == rounds, f"Incomplete {face} proof")
    return checks


def package(out, kind, source, target, files, checks):
    edition = EDITIONS[kind]
    mj, ja, _ = edition.names(kind, 0)
    gj, ja_gj, _ = edition.names(kind, 1)
    base_mj, base_ja, _ = previous.names(kind, 0)
    version = edition.version
    replace = files["MJ/REPLACE.txt"].decode()
    files["MJ/REPLACE.txt"] = (
        replace.replace(source.name, target.name)
        .replace(previous.VERSION, version)
        .replace(base_mj, mj)
        .replace(base_ja, ja)
        .replace("校正版を外す", "本版を外す")
        .replace("校正版の OTC", "本版の OTC")
        .encode()
    )
    for face, name in zip(FACES, (mj, gj), strict=True):
        key = f"{face}/NOTICE.txt"
        files[key] = (
            f"{name} v{version}, {face}\n"
            "Copyright (c) 2026 moji contributors.\n"
            f"Derived from Bunsen {kind} Preview v{previous.VERSION}.\n"
            "Earlier notices refer to earlier archives. The enclosed font terms still apply.\n"
            f"{previous.REPO}/releases/tag/{previous.TAG}\n\nPrevious release notice\n\n"
        ).encode() + files[key]
        if kind == "Gothic":
            for ext in ("tsv", "json"):
                files[f"{face}/proof.{ext}"] = (
                    gothic.ROOT / f"{face}.{ext}"
                ).read_bytes()
    info = {
        "version": version,
        "family": mj,
        "source_version": previous.VERSION,
        "source_zip_sha256": ARCHIVES[kind],
        "source_sha256": digest(source),
        "name": target.name,
        "bytes": target.stat().st_size,
        "sha256": digest(target),
        "faces": inspect(target),
        "wght": [300, 400, 700] if kind == "Mincho" else None,
        "regular": 400,
        "combining_pairs": 202,
        "vertical_gid": 1908,
        "verified": checks,
    }
    files["QA/candidate.json"] = (json.dumps(info, indent=2) + "\n").encode()
    change = (
        "通常版のリリース候補です。太さは 300〜700、既定値は 400 です。\n"
        "校正版1の輪郭、可変データ、文字対応と組版用テーブルを維持しました。\n"
        "小さい文字の白抜きや画の接触は、解像度・描画位置・ウェイトで変わります。"
        if kind == "Mincho"
        else "標準の太さ 400 に絞った校正版です。旧可変版の細字や太字は再現できません。\n"
        "太字を指定すると、アプリによっては標準の輪郭を太らせる擬似太字になります。\n"
        "旧文書の見た目を保つには、入れ替え前に PDF を保存し、必要に応じて v0.24.0 に戻してください。\n"
        f"校正版1から MJ 面 {checks['MJ']['redrawn']} 字形、GJ 面 {checks['GJ']['redrawn']} 字形を修正しました。\n"
        "各面の sources.tsv は校正版1までの出典です。今回の差分は同じフォルダーの\n"
        "proof.tsv と proof.json に記載しています。異体字と混植は引き続き校正中です。"
    )
    files["README.txt"] = f"""{ja}  /  {mj}   v{version}

{change}

安定版と同じ書体名です。既存の文書にも反映されます。
作業中のファイルと旧版を保存し、アプリを閉じてから旧版を無効にしてください。
{target.name} をインストールし、アプリを再起動してください。
本文では「{ja}」（{mj}）、行政事務標準文字の私用符号では
「{ja_gj}」（{gj}）を選択します。自動切り替えはアプリに依存します。
版番号を確認し、複製した文書で改行・縦書き・異体字・印刷を試してください。
元に戻すときは本版を無効にし、保存した旧版を再度有効にしてください。

MJ 面は IPA フォントライセンス v1.0、GJ 面は SIL OFL 1.1 です。
各面の NOTICE.txt とライセンス、MJ/Original/ の原版、MJ/REPLACE.txt の
差し替え手順、MJ/Moji_Joho.tsv の異体字対応、QA/candidate.json の検査記録を同梱しました。

入力した校正版1
{previous.REPO}/releases/tag/{previous.TAG}
安定版とその編集用データ
{previous.REPO}/releases/tag/bunsen-v0.24.0
""".encode()
    files[target.name] = target.read_bytes()
    previous.pack(out, kind, files, version=version)
    if kind == "Gothic":
        archive = out / f"Bunsen{kind}-v{version}.zip"
        require(archive.stat().st_size <= 70_000_000, "Gothic ZIP exceeds 70 MB")


def verify_web(source, out, kind):
    """For these pinned inputs WOFF2 reconstructs even glyf and loca byte-for-byte."""
    total = 0
    stem, style = source.stem.rsplit("-", 1)
    for index, face in enumerate(FACES):
        web = out / f"{stem}-{face}-{style}.woff2"
        total += web.stat().st_size
        with (
            TTFont(source, fontNumber=index, lazy=True) as original,
            TTFont(web, lazy=True) as decoded,
        ):
            tags = set(original.reader.keys())
            require(set(decoded.reader.keys()) == tags, "WOFF2 table inventory changed")
            for tag in sorted(tags):
                a, b = original.reader[tag], decoded.reader[tag]
                if tag == "head":
                    # WOFF2 sets flag bit 11 and recomputes checkSumAdjustment.
                    a = a[:8] + b[8:12] + a[12:16] + bytes([a[16] | 8]) + a[17:]
                require(a == b, f"WOFF2 changed {face} {tag}")
    if kind == "Gothic":
        require(total <= 22_000_000, "Gothic WOFF2s exceed 22 MB")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("published", type=Path, help="Directory with preview.1 ZIPs")
    parser.add_argument("out", type=Path, help="New output directory")
    parser.add_argument("--family", choices=EDITIONS)
    parser.add_argument("--web", action="store_true", help="Also export audit WOFF2s")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new output directory")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out.parent) as tmp:
        folder = Path(tmp)
        out = folder / "assets"
        out.mkdir()
        for kind in [args.family] if args.family else EDITIONS:
            source, files = unpack(args.published, folder, kind)
            target, changes = build(source, folder, kind, files)
            checks = validate(source, target, kind, changes, files)
            package(out, kind, source, target, files, checks)
            if args.web:
                previous.web_fonts(target, out, kind, EDITIONS[kind])
                verify_web(target, out, kind)
        sums = "".join(f"{digest(p)}  {p.name}\n" for p in sorted(out.iterdir()))
        (out / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")
        out.rename(args.out)


if __name__ == "__main__":
    main()
