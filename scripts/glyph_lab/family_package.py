"""Package the named Bunsen families using the published archives as inputs.

Original font programs, per-face source maps, the FreeType build in the local
proof and all upstream notices come from pinned releases. No network access.
See FAMILIES.md for the build, test and packaging commands.
"""

import argparse
import json
import os
import re
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from bunsen_families import EDITIONS, VERSION, build, verify
from duo_otc import digest, install, require

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[1]
RELEASES = "https://github.com/sorane-dev/moji/releases/download/bunsen-v"
PANGO_WEIGHTS = [300, 400, 473, 500, 600, 700]


def release_zip(folder, e):
    file = folder / (e.previous + ".zip")
    require(digest(file) == e.zip_sha, "wrong input archive " + file.name)
    return ZipFile(file)


def original(z, e, path):
    return z.read(e.previous + "/" + path)


def source_map(e):
    return "GJ/sources.tsv" if e.style == "Duo" else "sources.tsv"


def prepare(zips, work, system_python):
    """Generate the four OTCs and Pango proofs in an isolated work directory."""
    before = work / "before"
    before.mkdir(exist_ok=True, parents=True)
    for e in EDITIONS:
        source = before / e.source
        proof = work / "proofs" / e.stem
        proof.mkdir(parents=True, exist_ok=True)
        with release_zip(zips, e) as z:
            for path, dest in [
                (e.source, source),
                (source_map(e), proof / "sources.tsv"),
            ]:
                data = original(z, e, path)
                if dest.exists():
                    require(
                        digest(dest) == sha256(data).hexdigest(),
                        f"unexpected file {dest}",
                    )
                else:
                    with dest.open("xb") as f:
                        f.write(data)
        fonts = work / "fonts"
        build(source, fonts, e)
        subprocess.run(
            [
                system_python,
                LAB / "arc_pango.py",
                fonts / e.filename,
                e.style,
                proof / "sources.tsv",
                proof,
                "--renamed",
            ],
            check=True,
            env={**os.environ, "LC_ALL": "C.UTF-8"},
        )


def hint_guide(reports):
    """Bundle the guide named in the specimen along with its screen-weight baseline."""
    name = f"samples/screen-variants-v{VERSION}.json"
    sample = (LAB / name).read_bytes()
    require(
        json.loads(sample)["sha256"] == reports["BunsenMinchoScreen-VF.otc"]["sha256"],
        "stale screen variant report",
    )
    guide = (LAB / "HINTING.md").read_text(encoding="utf8")
    for page in ("FAMILIES.md", "PAN_COMPACT.md"):
        guide = guide.replace(
            f"]({page})",
            f"](https://github.com/sorane-dev/moji/blob/main/scripts/glyph_lab/{page})",
        )
    return {"HINTING.md": guide.encode(), name: sample}


def proof_assets(zips, reports):
    """Retain v0.12 measurement data and the exact WebAssembly used to make it."""
    e = next(e for e in EDITIONS if e.style == "Mincho")
    with release_zip(zips, e) as z:
        old = original(z, e, "specimen.html").decode()
        viewer = {
            name.removeprefix(e.previous + "/"): z.read(name)
            for name in z.namelist()
            if name.startswith(e.previous + "/CODE/viewer/")
        }

    def extract(pattern):
        matches = re.findall(pattern, old, re.MULTILINE)
        require(len(matches) == 1, "proof format changed: " + pattern)
        return matches[0]

    catalog = json.loads(extract(r"^const catalog=(.+);$"))
    require(len(catalog) == 6, "old catalog")
    for e in EDITIONS:
        r = reports[e.filename]
        source = catalog[e.source_sha]
        require(
            source["name"] == e.source and source["style"] == e.style,
            "wrong predecessor",
        )
        catalog[r["sha256"]] = {
            **source,
            "version": VERSION,
            "name": e.filename,
            "bytes": r["bytes"],
            "faces": [face["sha256"] for face in r["faces"]],
        }
    overlay = (LAB / "arc_overlay.js").read_text(encoding="utf8")
    replacements = {
        "CATALOG": json.dumps(catalog, separators=(",", ":")),
        "MEASURED": extract(r"^const measured=(.+);$"),
        "GJ": extract(r"^const gj=new Map\((.+)\);$"),
        "GUIDE": extract(r"^const guideData=(.+);$"),
        "OVERLAY": overlay.replace(
            "__WASM__", extract(r"atob\('(AGFzbQ[A-Za-z0-9+=/]+)'\)")
        ),
        "LOCAL": "",
    }
    html = (LAB / "arc_proof.html").read_text(encoding="utf8")
    for key, value in replacements.items():
        token = "__" + key + "__"
        require(html.count(token) == 1, f"missing token {key}")
        html = html.replace(token, value)
    require(not re.search(r"__[A-Z]+__", html), "unresolved template marker")
    require("CODE/viewer/NOTICE.txt" in viewer, "FreeType notices")
    return {"specimen.html": html.encode(), **viewer, **hint_guide(reports)}


def replacement(e):
    return f"""{e.label} の本文用MJ面をオリジナルのIPAmj明朝に差し替える方法

1. 文書と設定を保存してアプリを閉じます。GJ面を残す場合は、先にZIPの展開先で
   次のコマンドを実行します。Python 3.10以降で動作します。
   python compact_collection.py {e.filename} --split components
2. OSのフォント管理画面でこのOTCを無効化または削除します。両面が外れます。
   分割済みの場合はMJ面だけを外します。必要なら components/ 内の末尾が
   -GJ.ttf のファイルをインストールします。
3. この説明書と同じフォルダーにある Original/ipamjm00601.zip を展開します。
   ライセンスと Readme.txt を確認し、原版の ipamjm.ttf をインストールします。
   原版は https://moji.or.jp/mojikiban/font/ からも取得できます。
4. アプリを再起動し、文書中の「{e.label}」を「IPAmj明朝」に変更します。
   太さは標準に戻し、改行、縦組み、異体字を確認してください。
   原版は固定ウェイトで、文選明朝で補った8件の異体字指定には対応しません。

Replacing {e.english} (MJ) with the Original Program

Save your documents and close your applications. To keep GJ, use the split
command in step 1 above first. Remove this OTC (or only MJ if already split).
Install the separate -GJ.ttf if needed. Unzip Original/ipamjm00601.zip, read
its license and Readme.txt, and install the unmodified ipamjm.ttf. Restart
the applications. Change {e.english} to IPAmjMincho and reset the weight
to Regular. Check line breaks, vertical layout and variation sequences.
The original is also available from https://moji.or.jp/mojikiban/font/ .
""".encode()


def upstream(z, e):
    duo = e.style == "Duo"
    prefixes = ("MJ/", "GJ/") if duo else ("LICENSES/",)
    required = (
        [
            "MJ/IPA_Font_License_Agreement_v1.0.txt",
            "MJ/Original/ipamjm00601.zip",
            "MJ/Moji_Joho.tsv",
            "MJ/sources.tsv",
            "GJ/OFL.txt",
        ]
        if duo
        else ["OFL.txt"]
    )
    paths = [name.removeprefix(e.previous + "/") for name in z.namelist()]
    files = {
        p: original(z, e, p)
        for p in paths
        if p.startswith(prefixes) or p in ("OFL.txt", "NOTICE.txt", "sources.tsv")
    }
    require(all(p in files for p in [*required, source_map(e)]), "upstream materials")
    for group in e.groups if duo else [""]:
        key = (group + "/" if group else "") + "NOTICE.txt"
        name = e.family(group) if group else e.english
        notice = f"""{name} v{VERSION}
Copyright (c) 2026 moji contributors.
Updated family names, PostScript names and version metadata only.
The original outlines, character mappings, layout tables, hint data and
variable font data are unchanged from {e.previous}.
The enclosed font terms remain in effect.

Previous release notice
"""
        files[key] = notice.encode() + files[key]
    if duo:
        files["MJ/REPLACE.txt"] = replacement(e)
    return files


def intro(e):
    faces = "\n".join(
        f"  {g}    {e.family(g, True)}  /  {e.family(g)}" for g in e.groups
    )
    if e.style == "Duo":
        info = """旧称はDuoです。文選明朝 画面版には原版のヒント命令が残っています。
MJ面の異体字を番号で入力するときは、見本で MJ/sources.tsv を開いてください。
MJ面にはIPAフォントライセンスv1.0、GJ面にはSIL OFL 1.1が適用されます。
原版は MJ/Original/、差し替え手順は MJ/REPLACE.txt にあります。
各面の来歴と文字対応は MJ/ と GJ/ の NOTICE.txt と sources.tsv にあります。
MJ is under the IPA Font License Agreement v1.0. GJ is under SIL OFL 1.1.
See MJ/REPLACE.txt to replace the MJ font with the Original Program."""
    else:
        info = """旧称はPan-CJKです。同じ書体の v0.10.0 Pan-CJK 可変OTCも開くと、
軽量化前との比較ができます。KAGEは書体の系統を示す名称です。
個々の字形の出典や符号列は sources.tsv と NOTICE.txt に記録しています。
3面ともSIL Open Font License 1.1で配布します。OFL.txt と LICENSES/ を参照してください。
The three font faces are distributed under SIL OFL 1.1. See OFL.txt and NOTICE.txt."""
    if e.style == "Gothic":
        info += """
GJ面には旧版の字母から画の接触が残る字があります。GJ008609の右下の点など、
氏名を確認するときは明朝や原字の拡大表示と照合してください。"""
    version = e.previous.split("-v")[-1]
    return f"""{e.label}  /  {e.english}   v{VERSION}
{e.filename}

ZIPをすべて展開して specimen.html をブラウザで開き、「OTCを選ぶ」から
上記のファイルを選びます。通信もインストールも不要です。
太さは300から700まで連続して指定できます。標準は400です。

文書で使うときはOTCをインストールし、本文にMJ、補助に残りの面を指定します。
{faces}
アプリによっては面を個別に指定する必要があります。GJの私用符号は利用先と
対応表を合わせてください。旧名を指定した文書は自動では切り替わりません。

macOSでは書体メニューから日本語名を選んでください。Core Textで直接書体を
指定するプログラムには英語名を使ってください。日本語名から別の書体が選ばれる
場合があります。
PangoとCairoで複数の太さをPDFに出す場合は、書体選択の太さと可変軸の両方を
指定してください。たとえば500を選び、wght=473 と指定します。
検査結果 https://github.com/sorane-dev/moji/blob/bunsen-v{VERSION}/scripts/glyph_lab/PRINTING.md

{info}

OTCを使えない環境ではPython 3.10以降で可変TTFに分割できます。
  python compact_collection.py {e.filename} --split components

旧版からの変更は名称と版情報です。再作成には次のZIPに入っている
{e.source} と fonttools==4.69.1 を使います。
{RELEASES}{version}/{e.previous}.zip
SHA-256 (ZIP) {e.zip_sha}
SHA-256 (OTC) {e.source_sha}
  python bunsen_families.py {e.source} rebuilt

QA/ に旧版との照合結果と組版検査を、SHA256SUMS.txt に同梱物のハッシュを収めました。
小さな画面での見え方は HINTING.md、文選明朝 画面版の異体字の測定結果は
samples/screen-variants-v{VERSION}.json を参照してください。
プログラムのライセンスは CODE/、見本のFreeTypeの表示は CODE/viewer/ を参照してください。
""".encode()


def zip_bundle(path, files):
    """Fixed timestamps, a manifest over every member, and a read-back check."""
    require("SHA256SUMS.txt" not in files, "manifest already present")
    checks = {}
    with ZipFile(path, "x", compression=ZIP_DEFLATED, compresslevel=9) as z:

        def put(name, data):
            require(
                name and not name.startswith("/") and ".." not in name.split("/"),
                "unsafe member",
            )
            info = ZipInfo(path.stem + "/" + name, (2026, 12, 25, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            codec = (
                ZIP_STORED if name.endswith((".zip", ".png", ".webp")) else ZIP_DEFLATED
            )
            z.writestr(info, data, compress_type=codec, compresslevel=9)
            checks[info.filename] = sha256(data).hexdigest()

        for name, data in sorted(files.items()):
            put(name, data.read_bytes() if isinstance(data, Path) else data)
        manifest = "".join(f"{h}  {p.split('/', 1)[1]}\n" for p, h in checks.items())
        put("SHA256SUMS.txt", manifest.encode())
    with ZipFile(path) as z:
        require(z.namelist() == list(checks), "archive contents")
        for name, token in checks.items():
            require(sha256(z.read(name)).hexdigest() == token, "read-back " + name)
    print(path.name, path.stat().st_size, digest(path), flush=True)


def validated(zips, work):
    data = json.loads((work / "verification.json").read_text(encoding="utf8"))
    require(data["weights"] == PANGO_WEIGHTS, "shaping coverage")
    reports = {r["name"]: r for r in data["collections"]}
    require(
        len(reports) == len(EDITIONS) == len(data["collections"]), "collection count"
    )
    for e in EDITIONS:
        font = work / "fonts" / e.filename
        proof = work / "proofs" / e.stem
        report = reports[e.filename]
        actual = verify(work / "before" / e.source, font, e)
        require(
            all(report[k] == actual[k] for k in ("sha256", "bytes", "name")), "stale QA"
        )
        for f, check in zip(report["faces"], actual["faces"], strict=True):
            require(check.items() <= f.items(), "stale face QA")
            require(
                f["fontconfig"]
                and f["selectionChecks"] == 10
                and f["ots"]
                and f["shapingChecks"] == f["sequences"] * 12 > 0,
                "unverified shaping",
            )
        qa = json.loads((proof / "pango.json").read_text(encoding="utf8"))
        require(
            qa["font"] == actual["sha256"]
            and qa["styles"] == [e.family(g) for g in e.groups],
            "stale proof",
        )
        with release_zip(zips, e) as z:
            require(
                qa["sources"] == sha256(original(z, e, source_map(e))).hexdigest(),
                "stale roster",
            )
        require(
            qa["gj_per_weight"] == 9420 and qa["weights"] == PANGO_WEIGHTS,
            "GJ coverage",
        )
        require(
            qa["ex_cjk_per_weight"] == (0 if e.style == "Duo" else 50021), "EX coverage"
        )
    return reports


def code_terms():
    return {
        "CODE/" + name: ROOT / name
        for name in ("LICENSE-MIT", "LICENSE-APACHE", "LICENSE")
    }


def articles():
    base = ROOT / "site" / "public" / "bunsen"
    files = code_terms()
    for p in sorted(base.rglob("*")):
        if p.is_file() and p.suffix in (
            ".js",
            ".css",
            ".html",
            ".webp",
            ".png",
            ".svg",
        ):
            name = p.relative_to(base).as_posix()
            files[name] = p
    files["index.html"] = (
        (base / "index.html")
        .read_bytes()
        .replace(b'href="../index.html"', b'href="https://moji.sorane.dev/"')
    )
    return files


def package(zips, work, output):
    reports = validated(zips, work)
    shared = {**proof_assets(zips, reports), **code_terms()}
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        for e in EDITIONS:
            proof = work / "proofs" / e.stem
            with release_zip(zips, e) as z:
                files = upstream(z, e)
            qa = {
                "source": e.source,
                "source_sha256": e.source_sha,
                "weights": PANGO_WEIGHTS,
                "collection": reports[e.filename],
            }
            files.update(
                {
                    **shared,
                    e.filename: work / "fonts" / e.filename,
                    "README.txt": intro(e),
                    "QA/verification.json": (
                        json.dumps(qa, indent=2, ensure_ascii=False) + "\n"
                    ).encode(),
                    "QA/pango.json": proof / "pango.json",
                    "specimen.png": proof / "specimen.png",
                }
            )
            for script in ("compact_collection.py", "duo_otc.py", "bunsen_families.py"):
                files[script] = LAB / script
            zip_bundle(stage / f"{e.stem}-v{VERSION}.zip", files)
        zip_bundle(stage / f"Bunsen-Articles-v{VERSION}.zip", articles())
        checks = "".join(
            f"{digest(p)}  {p.name}\n" for p in sorted(stage.glob("*.zip"))
        )
        (stage / "SHA256SUMS.txt").write_text(checks, encoding="ascii")
        for item in stage.iterdir():
            target = output / item.name
            require(
                not target.exists() or digest(target) == digest(item),
                f"refusing to replace {target}",
            )
        for item in sorted(stage.iterdir()):
            install(item, output / item.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zips", type=Path, help="the four pinned original ZIPs")
    parser.add_argument(
        "work", type=Path, help="local build and verification directory"
    )
    parser.add_argument(
        "--system-python", default="/usr/bin/python3", help="Pango, Cairo, GI"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--prepare", action="store_true", help="build collections and Pango proofs"
    )
    mode.add_argument("--package", type=Path, help="destination for verified ZIPs")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.zips, args.work, args.system_python)
    else:
        package(args.zips, args.work, args.package)
