"""Build, verify and package the regular Bunsen Mincho. No network or publishing."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import bunsen_mincho as mincho
from duo_otc import digest, require
from family_package import zip_bundle
from mincho_quality import verify

LAB = Path(__file__).resolve().parent
ARCHIVE_SHA = "481f943f2892c4485e922d053225e93ec0fb3d57c14fdf73da21070a675e774b"
OTC_SHA = "451f7be049e435080d3631e691c003200db5cc6c6e46fe7b9a92833df92d2cd9"
NAME = f"BunsenMincho-v{mincho.VERSION}"


def specimen(html, previous, current):
    """Register both regular editions with the offline viewer's OTC and face checks."""
    pattern = r"^const catalog=(.+);$"
    matches = re.findall(pattern, html, re.MULTILINE)
    require(len(matches) == 1, "Unexpected specimen catalog")
    catalog = json.loads(matches[0])
    for version, report in (("0.22.0", previous), (mincho.VERSION, current)):
        require(
            report["name"] == mincho.FILENAME and len(report["faces"]) == 2,
            "Expected MJ and GJ",
        )
        catalog[report["sha256"]] = {
            "name": mincho.FILENAME,
            "version": version,
            "style": "Duo",
            "old": False,
            "bytes": report["bytes"],
            "faces": [f["sha256"] for f in report["faces"]],
        }
    line = "const catalog=" + json.dumps(catalog, separators=(",", ":")) + ";"
    return re.sub(pattern, lambda _: line, html, flags=re.MULTILINE).encode("utf-8")


def readme():
    return f"""文選明朝 通常版  /  Bunsen Mincho   v{mincho.VERSION}

ZIPをすべて展開して specimen.html を開き、「OTCを選ぶ」で
{mincho.FILENAME} を指定します。インストールせずに試し組みできます。
本文は「文選明朝」、行政事務標準文字の私用符号は「文選明朝 GJ面」です。
太さは300〜700、標準は400です。画面版は含みません。

v0.22.0 の標準輪郭を保持し、太さを変えると画が接触・交差した
MJ面48字とGJ面14字の移動量を修正しました。収録文字、異体字の指定、
送り幅、縦組み・横組みの置換は従来どおりです。
小さいサイズでの画のつぶれや異体字の読み分けは使用環境でも確認してください。

MJ面にはIPAフォントライセンスv1.0、GJ面にはSIL OFL 1.1を適用します。
各面の通知とライセンスは MJ/ と GJ/ にあります。MJの原版は MJ/Original/、
差し替え手順は MJ/REPLACE.txt に収録しています。

再構築には Python 3.12 と fonttools==4.69.1 を使います。
次の公開ZIPを別の場所で展開し、その通常版OTCを入力に指定します。
https://github.com/sorane-dev/moji/releases/download/bunsen-v0.22.0/{mincho.PREVIOUS}.zip

  python CODE/bunsen_mincho.py ../{mincho.PREVIOUS}/{mincho.FILENAME} rebuilt/{mincho.FILENAME}

入力のSHA-256    {mincho.BASE_SHA}
出力のSHA-256    {OTC_SHA}

変更した移動量は CODE/mincho_motion.tsv、検査結果は QA/ にあります。
従来の CODE/bunsen_enhance.py は v0.22.0 までの処理です。
検査とZIPの作成手順は次のページで確認できます。
https://github.com/sorane-dev/moji/blob/main/scripts/glyph_lab/MINCHO.md
""".encode()


def bundle(source, target, proof, report, destination):
    previous = json.loads(
        (source / "QA/verification.json").read_text(encoding="utf-8")
    )["collection"]
    require(
        previous["sha256"] == mincho.BASE_SHA
        and digest(target) == report["sha256"] == OTC_SHA,
        "Stale font or report",
    )
    pango = json.loads((proof / "pango.json").read_text(encoding="utf-8"))
    require(
        pango["font"] == OTC_SHA and pango["gj_per_weight"] == 9420,
        "Wrong fallback proof",
    )
    files = {
        p.relative_to(source).as_posix(): p for p in source.rglob("*") if p.is_file()
    }
    for path in ("SHA256SUMS.txt", "QA/enhance_report.json"):
        del files[path]
    files[mincho.FILENAME] = target
    for face in report["faces"]:
        key = face["face"] + "/NOTICE.txt"
        notice = f"""Bunsen Mincho v{mincho.VERSION}, {face["face"]} face
Derived from Bunsen Mincho v0.22.0. Adjusted weight deltas for {face["changed"]} glyphs.
The default outlines, names of the families and layout tables are unchanged.
See CODE/mincho_motion.tsv for the editable deltas and README.txt for the rebuild.
The enclosed font terms remain in effect.

Previous release notice
"""
        files[key] = notice.encode("utf-8") + files[key].read_bytes()
    for file in (
        "bunsen_mincho.py",
        mincho.LEDGER.name,
        "compact_collection.py",
        "duo_otc.py",
    ):
        files[f"CODE/{file}"] = LAB / file
    files["specimen.html"] = specimen(
        files["specimen.html"].read_text(encoding="utf-8"), previous, report
    )
    files["specimen.png"] = proof / "specimen.png"
    files["README.txt"] = readme()
    files["QA/pango.json"] = proof / "pango.json"
    data = {
        "version": mincho.VERSION,
        "previous": mincho.PREVIOUS + ".zip",
        "previous_otc_sha256": mincho.BASE_SHA,
        "ledger_sha256": digest(mincho.LEDGER),
        "collection": report,
    }
    files["QA/verification.json"] = (
        json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")
    zip_bundle(destination, files)


def package(archive, output, workers, system_python):
    require(workers > 0, "Positive worker count required")
    require(digest(archive) == ARCHIVE_SHA, f"Use the original {mincho.PREVIOUS}.zip")
    require(not output.exists(), "Use a new output directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp)
        with ZipFile(archive) as z:
            z.extractall(work)
        source = work / mincho.PREVIOUS
        base = source / mincho.FILENAME
        original = work / "ipamjm.ttf"
        with ZipFile(source / "MJ/Original/ipamjm00601.zip") as z:
            original.write_bytes(z.read(original.name))
        target = work / mincho.FILENAME
        mincho.build(base, target)
        require(digest(target) == OTC_SHA, "Unexpected Mincho build")
        proof = work / "proof"
        subprocess.run(
            [
                system_python,
                LAB / "arc_pango.py",
                target,
                "Duo",
                source / "GJ/sources.tsv",
                proof,
                "--renamed",
                "--version",
                mincho.VERSION,
            ],
            check=True,
        )
        report = verify(base, target, original, source, workers)
        stage = work / "dist"
        stage.mkdir()
        out = stage / (NAME + ".zip")
        bundle(source, target, proof, report, out)
        (stage / "SHA256SUMS.txt").write_text(
            f"{digest(out)}  {out.name}\n", encoding="ascii"
        )
        stage.rename(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path, help=mincho.PREVIOUS + ".zip")
    p.add_argument("output", type=Path, help="New directory for the ZIP and checksums")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument(
        "--system-python",
        default="/usr/bin/python3",
        help="Python with Pango, PyGObject and Cairo",
    )
    package(**vars(p.parse_args()))
