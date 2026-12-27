"""Package the verified Gothic OTC, editable sources and provenance as separate ZIPs."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from fontTools.ttLib import TTCollection
from fontTools.ttLib.sfnt import calcChecksum

if __package__:
    from . import gothic_ledger as ledger
    from . import gothic_names as names
    from . import gothic_release as release
    from .gothic_release import digest, read, require, save
else:
    import gothic_ledger as ledger
    import gothic_names as names
    import gothic_release as release
    from gothic_release import digest, read, require, save

ROOT = Path(__file__).resolve().parents[3]
TAG = f"bunsen-v{release.VERSION}"
BINARY = f"BunsenGothic-v{release.VERSION}"
SOURCES = f"BunsenGothic-Sources-v{release.VERSION}"
REPO = "https://github.com/sorane-dev/moji"


def notice(folder, file, text):
    source = folder / file
    previous = source.read_text(encoding="utf-8")
    source.write_text(
        text.strip() + "\n\nPrevious release notice\n\n" + previous, encoding="utf-8"
    )


def face_notices(root):
    notice(
        root,
        "MJ/NOTICE.txt",
        f"""Bunsen Gothic v{release.VERSION}, MJ (Face 0)
Derived from IPAmj Mincho 006.01 and IPAex Gothic 004.01.
Distributed under the IPA Font License Agreement v1.0.
The original files and the replacement instructions are in Original/ and REPLACE.txt.
This version revises outlines, counters, variable motion and optical spacing.
See sources.tsv for the v0.22.0 classification, direct character codes, Regular
reconstruction method and successive edits. Some IPAex components come from a
different character sharing the corresponding Mincho component.
The Noto Sans and Serif CJK fonts were used for paired training and evaluation.
No Noto glyph was used as a component donor.
The complete editable changes are in {SOURCES}.zip at
{REPO}/releases/tag/{TAG}.""",
    )
    notice(
        root,
        "MJ/REPLACE.txt",
        f"""文選ゴシック v{release.VERSION} のMJ面を原版に差し替える手順
Original/ipamjm00601.zip と Original/IPAexfont00401.zip に原版を収録しています。
必要な原版を展開し、ipamjm.ttf または ipaexg.ttf をインストールしてください。
使用中のアプリケーションを再起動し、IPAmj明朝またはIPAexゴシックを選択します。
可変ウェイト、私用領域、異体字の対応は原版と異なるため、差し替え後に組版を確認してください。""",
    )
    notice(
        root,
        "GJ/NOTICE.txt",
        f"""Bunsen Gothic v{release.VERSION}, GJ (Face 1)
Copyright (c) 2026 moji contributors. Distributed under SIL OFL 1.1.
Derived from the independent GJ face of Bunsen Gothic v0.22.0.
Updated variable motion, outline repairs and naming metadata.
sources.tsv restores the original 9,422 GJ ledger rows from {ledger.KAGE}
and identifies the 202 combining PUP glyphs composed from that version's
KAGE MJ outlines. Earlier notices below describe the historical multi-face
KAGE collections. This distribution includes only the GJ member from that line.
No new Reserved Font Name is declared.""",
    )


def readme(source):
    top = f"""文選ゴシック  /  Bunsen Gothic   v{release.VERSION}
{REPO}/releases/tag/{TAG}

"""
    if source:
        top += f"""このZIPには、v0.22.0から変更したグリフの編集用データを収録しています。
インストール用のOTCは {BINARY}.zip にあります。

再構築
  1. {REPO}/releases/tag/bunsen-v{release.BASE_VERSION}
     から {ledger.GOTHIC}.zip を取得し、展開してください。
  2. Python 3.12以降の仮想環境で次のコマンドを実行します。
     python -m pip install fonttools==4.69.1
     python CODE/gothic_release.py rebuild ../{ledger.GOTHIC}/{release.FILENAME} Sources {release.FILENAME}
  3. コマンドは前版、編集データ、再構築したOTCのSHA-256を照合します。
     出力には既存ファイルと異なるパスを指定してください。GPUは不要です。

Sources/MJ.jsonl と Sources/GJ.jsonl には、1行につき1グリフをGID順に保存しています。
収録範囲には太さの変位だけを変更したグリフも含みます。ほかはv0.22.0から引き継ぎます。
各点は [x, y, オンカーブなら1] の順です。輪郭は contours、横・縦の送りとサイドベアリングは
hmtx と vmtx に入っています。deltas はウェイトの正規化した支持領域と、輪郭の点に
ファントムポイント4点を加えた変位です。null は補間を表します。
再構築コマンドは公開版の照合用です。独自の変更には CODE/gothic_release.py の
restore_glyph を使い、別のファミリー名を設定して検査をやり直してください。

"""
    else:
        top += f"""{release.FILENAME} はMJ面とGJ面を収録した可変フォントです。
太さは300〜700、標準は400です。ZIPをすべて展開してからOTCをインストールしてください。
同名の旧版を使用中の場合は、フォント管理画面で重複の有無と版番号をご確認ください。

MJ面    文選ゴシック       Bunsen Gothic          61,360グリフ
GJ面    文選ゴシック GJ面  Bunsen Gothic GJ Face    9,624グリフ

今回の変更
  ・IPAexとNotoの明朝・ゴシックのペアを使い、変換と補正のモデルを再学習しました。
  ・縦横の線幅、曲線のつなぎ目、画端、囲みの形を調整しました。
  ・複数の予測が分離を支持する箇所で画の接触を検査し、条件を満たす場合だけ切り離しました。
  ・フォント内の文字対応、既定字形、縦書き、異体字とOpenTypeの機能を維持しています。

細かい画の密集、点や払いの形、本文サイズでの潰れには改善の余地があります。
すべての字形を人が確認したものではありません。重要な人名や異体字は実際の表示と印刷でご確認ください。
配布ファイルの検査結果は QA/、編集用の差分と再構築手順は {SOURCES}.zip にあります。

"""
    return (
        top
        + """検査結果の読み方
QA/checks.json は全グリフの機械検査と組版・異体字・小サイズの検査結果です。
QA/style-*.json と QA/profiles-*.json は v0.22.0 からの変化を調べる補助資料です。
valid（512字）、test（512字）、reserve（1,536字）の文字は重なりません。
各ファイルの review に比較上の注意点を残しています。Noto Sansと画の接続が異なる場合も
字形自体が異なる場合もあるため、検出数をそのまま誤字数とはみなせません。

出典と利用条件
MJ面にはIPAフォントライセンスv1.0、GJ面にはSIL OFL 1.1が適用されます。
MJ/Original/ に原版、MJ/REPLACE.txt に差し替え手順があります。
各面の出典は MJ/sources.tsv と GJ/sources.tsv、利用条件はそれぞれのディレクトリにあります。
MJの tier_v022 は前版の分類です。codes は直接符号化された文字を示します。
regular は標準の太さの作成方法、layers は補正を採用した段階です。IPAex部品を使った場合は
移植元のMJ面のグリフ番号、部位、位置の追加補正量（256px換算）も記録しています。
ウェイト名をPythonから確認する場合
freetype-py 2.5.1 の get_variation_info() では、GJ面のRegularの日英の名前を並べる際に
TypeError が出ることがあります。言語順を明示する例を CODE/gothic_names.py に収録しました。
  python -m pip install freetype-py==2.5.1
  python CODE/gothic_names.py BunsenGothic-VF.otc
インストールとソースからの再構築にはこの追加パッケージは不要です。
コードの利用条件は CODE/LICENSE をご参照ください。
SHA256SUMS.txt には同じディレクトリ内の配布ファイルの照合値を収録しています。
"""
    )


def inventory(directory):
    paths = sorted(x for x in directory.rglob("*") if x.is_file())
    require(
        paths and all(not p.is_symlink() for p in paths),
        "Invalid distribution contents",
    )
    return paths


def checksums(directory, entries):
    values = [f"{digest(p)}  {p.relative_to(directory).as_posix()}\n" for p in entries]
    (directory / "SHA256SUMS.txt").write_text(
        "".join(values), encoding="ascii", newline="\n"
    )


def archive(directory, out, epoch):
    require(not (directory / "SHA256SUMS.txt").exists(), "Stale checksums")
    checksums(directory, inventory(directory))
    stamp = datetime.fromtimestamp(epoch, UTC).timetuple()[:6]
    with ZipFile(out, "x") as z:
        for p in inventory(directory):
            info = ZipInfo(p.relative_to(directory.parent).as_posix(), stamp)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            method = ZIP_STORED if p.suffix in (".zip", ".png") else ZIP_DEFLATED
            z.writestr(info, p.read_bytes(), compress_type=method, compresslevel=6)
    with ZipFile(out) as z:
        require(len(z.namelist()) == len(inventory(directory)), "Incomplete archive")
        for p in inventory(directory):
            name = p.relative_to(directory.parent).as_posix()
            with z.open(name) as src:
                require(
                    hashlib.file_digest(src, "sha256").hexdigest() == digest(p),
                    f"Changed contents {name}",
                )


def verify(released, proof):
    """A release must have its own full checks even when only names changed."""
    actual = released / release.FILENAME
    tested = proof / "BunsenGothic-QA-VF.otc"
    manifest = read(released / "promotion.json")
    gate = release.check_proof(tested, proof / "checked.json")
    public = release.check_proof(actual, released / "checked.json")
    require(
        manifest["sha256"] == public["sha256"]
        and manifest["proof"] == gate["sha256"]
        and manifest["version"] == release.VERSION
        and manifest["report"] == digest(proof / "checked.json"),
        "Wrong proof or promoted file",
    )
    require(
        all(
            gate[k] == public[k]
            for k in ("shaping", "variants", "face-0", "face-1", "regressions")
        )
        and all(
            gate["screen"][k] == public["screen"][k] for k in ("components", "glyphs")
        ),
        "Different test results after promotion",
    )
    data = read(released / "Sources/sources.json")
    require(
        data["sha256"] == public["sha256"] == digest(released / "rebuilt.otc")
        and data["previous_sha256"] == release.BASE_HASH,
        "Inconsistent source reproduction",
    )
    for k in release.FACES:
        require(
            data["faces"][k]["sha256"] == digest(released / "Sources" / (k + ".jsonl")),
            "Corrupt source data",
        )
    return manifest, public


def parts(proof, directories, accepted):
    """Check that both topology-changing steps refer to the proof under review."""
    require(len(directories) >= 2, "Expected both topology checks")
    verified = read(proof / "components.json")
    require(
        verified["output"] == digest(proof / "BunsenGothic-QA-VF.otc")
        and verified["rebuilt"] == 49574
        and verified["checked"] == len(verified["records"])
        and verified["edits"] == digest(directories[-1] / "edits.json")
        and set(map(int, verified["records"])) == accepted[directories[-1].name],
        "Component records do not match the proof",
    )
    cert = read(directories[-2] / "verified.json")
    require(
        cert["output"] == verified["input"]
        and cert["checked"] == len(accepted[directories[-2].name]),
        "Unverified gap corrections",
    )
    return verified["records"]


def sample(path, font_hash):
    report = read(path.with_suffix(".json"))
    require(
        report["font"] == font_hash
        and report["png"] == digest(path)
        and report["version"] == release.VERSION,
        "Unrelated specimen",
    )
    runs = report["runs"]
    require(
        {r["face"] for r in runs} == {0, 1}
        and {300, 400, 500, 600, 700}.issubset({r["weight"] for r in runs})
        and all(
            r["gids"]
            and min(r["gids"]) > 0
            and max(r["gids"]) < release.COUNTS[r["face"]]
            for r in runs
        ),
        "Incomplete specimen",
    )
    return report


def face_details(path, fonts, checks):
    """Retain the v0.22 verification fields and enforce independently extractable faces."""
    # compact_collection also imports the sibling duo_otc module.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    try:
        from compact_collection import inspect
    finally:
        sys.path.pop(0)

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        stats = inspect(path, folder)
        for i, area in enumerate(stats):
            part = folder / str(i)
            require(
                digest(part) == area["sha256"]
                and calcChecksum(part.read_bytes()) == release.SFNT_CHECKSUM,
                f"Invalid standalone checksum for face {i}",
            )
    result = []
    for font, area, check in zip(fonts.fonts, stats, checks, strict=True):
        require(
            check["tables"] == area["tables"]
            and check["glyphs"] == font["maxp"].numGlyphs,
            "Changed face or directory",
        )
        result.append(
            {
                **check,
                **area,
                "has_hvar": "HVAR" in font,
                "has_cvar": "cvar" in font,
                "has_stat": "STAT" in font,
            }
        )
    return result


def diagnostics(directory, font_hash):
    """Keep descriptive comparisons, including warnings, separate from required checks."""
    reports = {}
    seen = set()
    manifests = []
    references = set()
    for label, split, size in (
        ("valid", "noto-valid", 512),
        ("test", "noto-test", 512),
        ("reserve", "noto-test", 1536),
    ):
        style = read(directory / f"style-{label}.json")
        profiles = read(directory / f"profiles-{label}.json")
        sources = style["sources"]
        gids = {row["gid"] for row in style["rows"]}
        require(
            sources["base"] == release.BASE_HASH
            and sources["candidate"] == font_hash
            and profiles["sources"] == sources
            and style["split"] == profiles["split"] == split
            and style["freetype"] == profiles["freetype"]
            and (style["size"], style["weight"]) == (256, 400)
            and len(gids)
            == len(style["rows"])
            == style["groups"]["all"]["count"]
            == profiles["count"]
            == size
            and not (gids & seen)
            and 0 < min(gids) <= max(gids) < release.COUNTS[0]
            and all(r["gid"] in gids for r in profiles["contacts"]["changed"])
            and set(profiles["samples"])
            == {f"{w}_{n}" for w in (300, 400, 700) for n in (192, 384)}
            and all(isinstance(r["review"], list) for r in (style, profiles)),
            f"Unrelated or incomplete comparison for {label}",
        )
        seen.update(gids)
        references.add(style["noto_sans"])
        manifests.append(sources["data"])
        reports[f"style-{label}.json"] = style
        reports[f"profiles-{label}.json"] = profiles
    require(
        len(references) == 1 and manifests[0] == manifests[1] != manifests[2],
        "Expected a common reference and a separate reserve manifest",
    )
    return reports


def package(args):
    proof, target = args.proof, args.release
    promotion, checks = verify(target, proof)
    comparisons = diagnostics(target, checks["sha256"])
    epoch = promotion["epoch"]
    path = target / release.FILENAME
    edits = ledger.edit_sets(args.layers)
    records = parts(proof, args.layers, edits)
    results = read(target / "Sources/sources.json")
    info = {
        "version": release.VERSION,
        "tag": TAG,
        "previous": ledger.GOTHIC + ".zip",
        "previous_otc_sha256": release.BASE_HASH,
        "collection": {
            "name": release.FILENAME,
            "sha256": checks["sha256"],
            "bytes": checks["bytes"],
        },
        "glyph_sources": results["faces"],
        "layers": [{"name": name, "glyphs": len(ids)} for name, ids in edits.items()],
        "base_archives": {
            ledger.GOTHIC + ".zip": ledger.GOTHIC_SHA,
            ledger.KAGE + ".zip": ledger.KAGE_SHA,
        },
    }
    require(not args.out.exists(), "Use a new output directory")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as temp:
        temp = Path(temp)
        common = temp / "common"
        common.mkdir()
        ledger.previous(args.previous, common)
        with TTCollection(path, lazy=True, checkChecksums=2) as c:
            info["collection"]["faces"] = face_details(path, c, promotion["checks"])
            for f in c.fonts:
                for key in tuple(f.reader.keys()):
                    f.reader[key]
            ledger.gj_ledger(args.kage, c[1], common / "GJ/sources.tsv")
            ledger.mj_ledger(
                common / "MJ/sources.tsv", c[0], args.regular, records, edits
            )
        face_notices(common)
        code = common / "CODE"
        code.mkdir()
        for key in ("LICENSE", "LICENSE-MIT", "LICENSE-APACHE"):
            shutil.copyfile(ROOT / key, code / key)
        shutil.copyfile(Path(release.__file__), code / "gothic_release.py")
        shutil.copyfile(Path(names.__file__), code / "gothic_names.py")
        qa = common / "QA"
        qa.mkdir()
        for filename, report in comparisons.items():
            save(qa / filename, report)
        info["named_instances"] = names.inspect_weights(path)
        save(qa / "verification.json", info)
        save(qa / "checks.json", checks)
        save(qa / "promotion.json", promotion)
        if args.specimen:
            save(qa / "specimen.json", sample(args.specimen, checks["sha256"]))
        save(
            qa / "corrections.json",
            {
                k: {
                    "match": r["match"],
                    "margin": r["margin"],
                    "offset": r.get("offset"),
                }
                for k, r in records.items()
            },
        )
        splits = read(args.layers[-2] / "review.json")["records"]
        save(
            qa / "separations.json",
            {str(i): splits[str(i)] for i in sorted(edits[args.layers[-2].name])},
        )
        dist = temp / "dist"
        dist.mkdir()
        for name, source in [(BINARY, False), (SOURCES, True)]:
            folder = temp / name
            shutil.copytree(common, folder)
            (folder / "README.txt").write_text(
                readme(source), encoding="utf-8", newline="\n"
            )
            if source:
                out = folder / "Sources"
                out.mkdir()
                for member in ("MJ.jsonl", "GJ.jsonl", "sources.json"):
                    shutil.copyfile(target / "Sources" / member, out / member)
            else:
                shutil.copyfile(path, folder / release.FILENAME)
            archive(folder, dist / (name + ".zip"), epoch)
        if args.specimen:
            require(
                args.specimen.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"),
                "Expected PNG specimen",
            )
            preview = dist / f"BunsenGothic-Specimen-v{release.VERSION}.png"
            shutil.copyfile(args.specimen, preview)
            require(
                digest(preview) == read(qa / "specimen.json")["png"],
                "Specimen changed during packaging",
            )
        checksums(dist, inventory(dist))
        require(digest(path) == checks["sha256"], "Changed release")
        dist.rename(args.out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("previous", "kage", "proof", "release", "regular", "out"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument(
        "--layers",
        nargs="+",
        type=Path,
        required=True,
        help="MJ layers in order, finishing with verified separations and components",
    )
    parser.add_argument("--specimen", type=Path)
    args = parser.parse_args()
    package(args)
    print((args.out / "SHA256SUMS.txt").read_text(), end="")


if __name__ == "__main__":
    main()
