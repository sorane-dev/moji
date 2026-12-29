"""Build the separately named Bunsen v0.25.0-preview.1 packages from v0.24.0."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from compact_collection import inspect
from duo_otc import digest, require
from export_bunsen_audit_fonts import set_compression_quality
from fontTools.ttLib import TTFont
from probe_bunsen_024 import (
    EXPECTED,
    NOTES,
    ROOT,
    VAR_TABLES,
    build_trials,
    check_pair,
    codepoints,
    trial,
)

VERSION = "0.25.0-preview.1"
REPO = "https://github.com/sorane-dev/moji"
TAG = f"bunsen-v{VERSION}"
LAB = Path(__file__).resolve().parent
ARCHIVES = {
    "Gothic": "a743d32f302028566dbc564210ba7ee70fab58b1b59d4f715fea8e7b136fef24",
    "Mincho": "3fb7ab6f36be8e91590d4cf053ef7ef17ee7ce809a933da598d42cee5ffbd04a",
}
FAMILIES = {"Gothic": "文選ゴシック", "Mincho": "文選明朝"}
REVIEW_SHA = "c574a73c70323c78ab8281a3652ded387d07f9e4f5fc81c045e9607ddafc9fe0"


@dataclass(frozen=True)
class Edition:
    version: str
    revision: float
    english: str = ""
    japanese: str = ""

    def names(self, kind, index):
        english = f"Bunsen {kind} {self.english}".rstrip()
        japanese = f"{FAMILIES[kind]} {self.japanese}".rstrip()
        ps = english.replace(" ", "")
        if index:
            english += " GJ Face"
            japanese += " GJ面"
            # The two original GJ faces have different PostScript suffixes.
            ps += "GJFace" if kind == "Mincho" and not self.english else "GJ"
        return english, japanese, ps


PREVIEW = Edition(VERSION, 0.25, "Preview", "校正版")
names = PREVIEW.names


def stamp(font, index, *, kind, edition=PREVIEW):
    english, japanese, ps = edition.names(kind, index)
    for record in font["name"].names:
        family = (
            japanese if (record.platformID, record.langID) == (3, 0x411) else english
        )
        # v0.24.0's Macintosh family and full name include the face suffix.
        if (
            not edition.english
            and kind == "Gothic"
            and index == 0
            and record.platformID == 1
            and record.nameID in (1, 4)
        ):
            family += " MJ"
        text = {
            1: family,
            16: family,
            4: family + " Regular",
            3: f"{edition.version};MOJI;{ps}-Regular",
            5: f"Version {edition.version}",
            6: ps + "-Regular",
            25: ps,
        }.get(record.nameID)
        if record.nameID >= 256 and record.toUnicode().startswith("Bunsen"):
            text = ps + "-" + record.toUnicode().split("-", 1)[1]
        if text is not None:
            record.string = text.encode(record.getEncoding())
    font["head"].fontRevision = edition.revision
    font["head"].modified = 3_881_314_800  # 2026-12-29 00:00 JST, Mac epoch


def check_face(font, kind, index, edition=PREVIEW):
    english, japanese, ps = edition.names(kind, index)
    table = font["name"]
    require(font["head"].fontRevision == edition.revision, "Incorrect font revision")
    require(font["OS/2"].usWeightClass == 400, "Expected Regular")
    for lang, family in [(0x409, english), (0x411, japanese)]:
        require(table.getName(1, 3, 1, lang).toUnicode() == family, "Wrong family")
    require(table.getDebugName(5) == f"Version {edition.version}", "Incorrect version")
    require(table.getDebugName(6) == ps + "-Regular", "Wrong PostScript name")
    if kind == "Gothic":
        require(not VAR_TABLES.intersection(font.keys()), "Gothic must be static")
        require(all(n.nameID < 256 and n.nameID != 25 for n in table.names), "VF names")
    else:
        (axis,) = font["fvar"].axes
        require(
            (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue)
            == ("wght", 300, 400, 700),
            "Mincho axis changed",
        )
        require(table.getDebugName(25) == ps, "Wrong VF prefix")
        for inst in font["fvar"].instances:
            if inst.postscriptNameID != 0xFFFF:
                require(
                    table.getDebugName(inst.postscriptNameID).startswith(ps + "-"),
                    "Instance name collision",
                )
    return font["maxp"].numGlyphs


def preview(source, folder, kind):
    style = "Regular" if kind == "Gothic" else "VF"
    target = folder / f"Bunsen{kind}Preview-{style}.otc"
    trial(source, target, "metadata", partial(stamp, kind=kind))
    for index in range(2):
        with TTFont(target, fontNumber=index, lazy=True, checkChecksums=2) as font:
            for tag in list(font.reader.keys()):
                font.reader[tag]  # validate every table checksum
            check_face(font, kind, index)
    return target


def web_fonts(source, out, kind, edition=PREVIEW):
    set_compression_quality(5)
    stem, style = source.stem.rsplit("-", 1)
    for index, face in enumerate(("MJ", "GJ")):
        target = out / f"{stem}-{face}-{style}.woff2"
        with TTFont(
            source, fontNumber=index, recalcTimestamp=False, recalcBBoxes=False
        ) as font:
            count = check_face(font, kind, index, edition)
            font.flavor = "woff2"
            font.save(target)
            with TTFont(target, lazy=True) as decoded:
                require(
                    check_face(decoded, kind, index, edition) == count,
                    "WOFF2 lost glyphs",
                )
                for tag in ("cmap", "GSUB", "hmtx", "vmtx", "gvar"):
                    if tag in font:
                        require(
                            decoded.reader[tag] == font.reader[tag],
                            f"WOFF2 changed {tag}",
                        )
        print(target.name, digest(target), flush=True)


def unpack(published, folder, kind):
    base = f"Bunsen{kind}-v0.24.0"
    archive = published / f"{base}.zip"
    require(digest(archive) == ARCHIVES[kind], f"Unexpected {archive.name}")
    source = folder / f"Bunsen{kind}-VF.otc"
    with ZipFile(archive) as z:
        source.write_bytes(z.read(f"{base}/{source.name}"))
        files = {
            name.removeprefix(base + "/"): z.read(name)
            for name in z.namelist()
            if name.startswith((base + "/MJ/", base + "/GJ/"))
            and not name.endswith("/")
        }
    return source, files


def registry(data, mapping):
    rows = csv.DictReader(data.decode().splitlines(), delimiter="\t")
    added = {}
    seen = set()
    for row in rows:
        seq = codepoints(row["sequence"])
        require(
            seq not in seen and mapping[seq] == int(row["gid"]), "Moji_Joho mismatch"
        )
        seen.add(seq)
        if row["added"] == "1":
            added[seq] = row["name"]
    require(len(seen) == 11392 and added == EXPECTED, "Unexpected Moji_Joho coverage")


def checksums(files):
    return "".join(
        f"{hashlib.sha256(files[k]).hexdigest()}  {k}\n" for k in sorted(files)
    ).encode()


def pack(out, name, files, *, version=VERSION):
    files = dict(files)
    for filename in ("LICENSE", "LICENSE-APACHE", "LICENSE-MIT"):
        files[f"CODE/{filename}"] = (ROOT / filename).read_bytes()
    files["SHA256SUMS.txt"] = checksums(files)
    stem = f"Bunsen{name}-v{version}"
    target = out / (stem + ".zip")
    with ZipFile(target, "x") as archive:
        for path, data in sorted(files.items()):
            info = ZipInfo(f"{stem}/{path}", (2026, 12, 28, 15, 0, 0))
            info.external_attr = 0o100644 << 16
            stored = path.endswith((".zip", ".png"))
            archive.writestr(
                info,
                data,
                ZIP_STORED if stored else ZIP_DEFLATED,
                compresslevel=None if stored else 9,
            )
    print(target.name, target.stat().st_size, digest(target), flush=True)


def package(out, kind, source, prototype, target, files):
    gothic = kind == "Gothic"
    mj, ja, _ = names(kind, 0)
    gj, ja_gj, _ = names(kind, 1)
    change = (
        "太さを標準の 400 に固定し、既存の字形に異体字指定を 8 件追加しました。"
        if gothic
        else "太さは 300〜700（既定 400）です。MJ 面の 9 字形で点の移動量を修正しました。"
    )
    limits = (
        "画の密集、白抜き、MJ と GJ を混ぜたときの濃さを校正中です。"
        if gothic
        else "小数ウェイトの接触候補 101 字形と小サイズの白抜きを判定中です。"
    )
    if not gothic:
        files["CODE/mincho-motion-trial.tsv"] = (
            NOTES / "mincho-motion-trial.tsv"
        ).read_bytes()
    files[target.name] = target.read_bytes()
    files["README.txt"] = f"""{ja}  /  {mj}   v{VERSION}
{REPO}/releases/tag/{TAG}

この版は校正用です。安定版 v0.24.0 と別名で試せます。
ZIP を展開し、{target.name} をインストールしてください。
本文に「{ja}」（{mj}）を選び、行政事務標準文字の私用符号には
「{ja_gj}」（{gj}）を指定します。自動での切り替えはアプリの設定に依存します。

{change}
MJ 面で「ㇷ゚」と互換私用符号 U+100242 の縦組みをそろえました。
{limits}
重要な文書は元の書体を保ち、複製した文書で異体字、改行、印刷結果を確認してください。

MJ 面の利用条件は IPA フォントライセンス v1.0、GJ 面は SIL OFL 1.1 です。
MJ/Original/ に原版、MJ/REPLACE.txt に差し替え手順を同梱しています。
各面の NOTICE.txt と sources.tsv に出典、MJ/Moji_Joho.tsv に異体字の対応があります。
ゴシックの sources.tsv の codes は直接の符号だけを記録します。
QA/preview.json はこの校正版の元ファイル、比較結果と SHA-256 の記録です。
検証・再構築の手順と編集用の差分
{REPO}/blob/{TAG}/docs/bunsen-1.0/preview.md
安定版とその編集用データ
{REPO}/releases/tag/bunsen-v0.24.0
""".encode()
    for face, family in [("MJ", mj), ("GJ", gj)]:
        key = face + "/NOTICE.txt"
        files[key] = (
            f"""{family} v{VERSION}, {face}
Copyright (c) 2026 moji contributors.
Derived from Bunsen {kind} v0.24.0. The enclosed font terms remain in effect.
See README.txt for the changes. Earlier file references below are to the original packages.
{REPO}/releases/tag/bunsen-v0.24.0

Previous release notice

""".encode()
            + files[key]
        )
    for script in ("duo_otc.py", "compact_collection.py"):
        files[script] = (LAB / script).read_bytes()
    key = "MJ/REPLACE.txt"
    replace = files[key].decode()
    if gothic:
        replace = replace.replace("文選ゴシック v0.24.0", f"{ja} v{VERSION}").replace(
            "可変ウェイト、私用領域", "収録字形、私用領域"
        )
        replace += f"""
校正版を外す際は文書を保存し、アプリを閉じてから OTC を無効化します。
GJ 面を残す場合、先に ZIP の展開先で Python 3.10 以降を使って分割します。
  python compact_collection.py {target.name} --split components
校正版の OTC を外した後、components/ 内の末尾が -GJ.ttf のファイルを使用します。
"""
    else:
        replace = (
            replace.replace(source.name, target.name)
            .replace("文選明朝", ja)
            .replace("Bunsen Mincho", mj)
        )
    files[key] = replace.encode()
    report = {
        "version": VERSION,
        "family": mj,
        "source_sha256": digest(source),
        "trial_sha256": digest(prototype),
        "metadata_only_since_trial": ["head", "name"],
        "name": target.name,
        "bytes": target.stat().st_size,
        "sha256": digest(target),
        "faces": inspect(target),
        "added_ivs": len(EXPECTED) if gothic else 0,
        "wght": None if gothic else [300, 400, 700],
        "regular": 400,
        "mj_inputs": 76474,
        "combining_pairs": 202,
        "vertical_gid": 1908,
        "motion_edits": 0 if gothic else 9,
    }
    files["QA/preview.json"] = (json.dumps(report, indent=2) + "\n").encode()
    pack(out, kind + "Preview", files)


def review_package(out, viewer):
    require(digest(viewer) == REVIEW_SHA, "Not the reviewed offline proof")
    files = {"review.html": viewer.read_bytes()}
    paths = [
        NOTES.parent / "bunsen-1.0.md",
        NOTES / "baseline.md",
        NOTES / "preview.md",
        NOTES / "examples.png",
        NOTES / "gothic-counters.tsv",
        NOTES / "gothic-gj-source.tsv",
        NOTES / "gothic-mixed.tsv",
        NOTES / "mincho-counters.tsv",
        NOTES / "mincho-fractions.tsv",
        NOTES / "mincho-motion-trial.tsv",
    ]
    for path in paths:
        data = path.read_bytes()
        if path.suffix == ".md":
            # Keep local proof links usable. Code references live on the tagged tree.
            prefix = "](../../" if path.parent == NOTES else "](../"
            data = data.replace(prefix.encode(), f"]({REPO}/blob/{TAG}/".encode())
        files[str(path.relative_to(ROOT))] = data
    files["README.txt"] = f"""文選 1.0 に向けた字形の確認表  /  v{VERSION}

展開後に review.html をブラウザーで開きます。フォントのインストールは不要です。
確認表の画像は v0.24.0 と変更を個別に試した時点のものです。校正版ではそれらの変更を
統合し、書体名を変更しました。確認表にあるハッシュは画像の作成に使ったファイルを示します。
配布用 OTC のハッシュは各書体の ZIP 内の SHA256SUMS.txt にあります。
判定を引き継ぐ場合は、画面の保存機能で JSON ファイルを書き出してください。

docs/bunsen-1.0.md に計画、docs/bunsen-1.0/ に実測値、判定候補と配布手順があります。
文字画像の出典と検証条件は同フォルダーの baseline.md を参照してください。
コードへのリンクは GitHub を開きます。
{REPO}/releases/tag/{TAG}
""".encode()
    pack(out, "Review", files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "published", type=Path, help="Directory with both original v0.24.0 ZIPs"
    )
    parser.add_argument("out", type=Path, help="New output directory")
    parser.add_argument(
        "--review", type=Path, help="Include the pinned offline review.html"
    )
    parser.add_argument(
        "--web", action="store_true", help="Also export four audit WOFF2s"
    )
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new output directory")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out.parent) as tmp:
        folder = Path(tmp)
        out = folder / "assets"
        out.mkdir()
        if args.review:
            review_package(out, args.review)
        gothic, gfiles = unpack(args.published, folder, "Gothic")
        mincho, mfiles = unpack(args.published, folder, "Mincho")
        g, m = build_trials(gothic, mincho, folder)
        final_g = preview(g, folder, "Gothic")
        final_m = preview(m, folder, "Mincho")
        mj = check_pair(gothic, mincho, final_g, final_m)
        registry(mfiles["MJ/Moji_Joho.tsv"], mj)
        # Gothic sources.tsv lists only direct codes. Add the verified IVS index separately.
        gfiles["MJ/Moji_Joho.tsv"] = mfiles["MJ/Moji_Joho.tsv"]
        gfiles["MJ/UNICODE-LICENSE-V3.txt"] = mfiles["MJ/UNICODE-LICENSE-V3.txt"]
        package(out, "Gothic", gothic, g, final_g, gfiles)
        package(out, "Mincho", mincho, m, final_m, mfiles)
        if args.web:
            web_fonts(final_g, out, "Gothic")
            web_fonts(final_m, out, "Mincho")
        sums = "".join(f"{digest(p)}  {p.name}\n" for p in sorted(out.iterdir()))
        (out / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")
        out.rename(args.out)


if __name__ == "__main__":
    main()
