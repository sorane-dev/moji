"""Prepare Bunsen Mincho Duo Compact and Screen archives, including editable sources."""

import argparse
import hashlib
import shutil
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from compact_build import RELEASE
from compact_collection import inspect
from compact_history import save
from compact_specimen import make
from fit_compact import COMPACT
from fit_roster import require
from pan_plan import digest, read

LAB = Path(__file__).resolve().parent
ROOT = "https://github.com/sorane-dev/moji/releases/"
TAG = "bunsen-v" + RELEASE
LINK = ROOT + "download/" + TAG + "/"
VARIANTS = ("Compact", "Screen")
STEMS = {v: f"BunsenMincho-Duo-{v}-v{RELEASE}" for v in VARIANTS}
SOURCE = f"BunsenMincho-Duo-Compact-Sources-v{RELEASE}"
PRIOR = "1b0a932c837b9de652747ec0cb4edaf10282d10fa20eb44272d3c77855f97be1"
GROUPS = ("MJ", "GJ")


def sha(blob):
    return digest(blob) if isinstance(blob, Path) else hashlib.sha256(blob).hexdigest()


def write(path, files):
    require(not path.exists(), f"destination exists {path}")
    tokens = {name: sha(data) for name, data in files.items()}
    sums = "".join(f"{tokens[k]}  {k}\n" for k in sorted(tokens)).encode()
    files = {**files, "SHA256SUMS.txt": sums}
    with ZipFile(path, "x") as archive:
        for name, data in sorted(files.items()):
            require(name[0] != "/" and ".." not in Path(name).parts, "unsafe name")
            info = ZipInfo(path.stem + "/" + name, date_time=(2026, 12, 24, 0, 0, 0))
            info.external_attr = 0o100644 << 16
            info.create_system = 3
            info.compress_type = ZIP_STORED if name.endswith((".zip", ".png")) else ZIP_DEFLATED
            with archive.open(info, "w") as dest:
                if isinstance(data, Path):
                    with data.open("rb") as src:
                        shutil.copyfileobj(src, dest, 1024 * 1024)
                else:
                    dest.write(data)
    with ZipFile(path) as archive:
        require(len(archive.namelist()) == len(files), "file count")
        for key, value in files.items():
            h = hashlib.sha256()
            with archive.open(path.stem + "/" + key) as src:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    h.update(chunk)
            require(h.hexdigest() == (tokens.get(key) or sha(value)), f"verification failed {key}")
    print(path.name, len(files), path.stat().st_size, digest(path), flush=True)


def instructions():
    return """文選明朝 二面版 軽量版 MJ・画面版 MJ をオリジナルのIPAmj明朝に差し替える方法

1. 文書と設定を保存してアプリを閉じます。GJを残す場合は先に、配布ZIPの展開先で
   利用中の版に対応するコマンドを一つ実行します。Python 3.10以降で動作します。
   python compact_collection.py BunsenMincho-Duo-Compact-VF.otc --split components
   python compact_collection.py BunsenMincho-Duo-Screen-VF.otc --split components
2. OSのフォント管理画面で使っていたOTCを無効化または削除します。両面が外れます。
   分割して使っていた場合はMJ面だけを外します。GJ面を戻すときは components/ の
   名前が -GJ.ttf で終わるファイルをインストールしてください。
3. このファイルと同じフォルダーの Original/ipamjm00601.zip を展開します。
   ライセンスと Readme.txt を確認してオリジナルの ipamjm.ttf をインストールします。
   原版は https://moji.or.jp/mojikiban/font/ からも取得できます。
4. アプリを再起動し、文書中の軽量版 MJ または画面版 MJ を「IPAmj明朝」に変更して
   太さを標準に戻し、改行と縦組みを確認します。原版は固定ウェイトで、二面版で
   追加した8件の異体字指定には対応しません。フォント名は自動では切り替わりません。

Replacing the MJ face with the Original Program
Save your work and close the applications. To keep GJ separately, first run the
matching split command above. Remove the entire collection (or only MJ if split)
and install the file ending in -GJ.ttf if needed. Unzip Original/ipamjm00601.zip,
read the enclosed terms and install the unmodified ipamjm.ttf. Restart your apps
and select IPAmjMincho instead of Bunsen Mincho Duo Compact MJ or Bunsen Mincho Duo
Screen MJ. Reset weight to Regular. Check line breaks, vertical layout and IVSes.
The original can also be obtained from https://moji.or.jp/mojikiban/font/ .
""".encode()


def notices(prior):
    manifest = prior / "SHA256SUMS.txt"
    require(digest(manifest) == PRIOR, "expected extracted BunsenMincho-Duo-OTC-v0.10.0")
    files = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        token, name = line.split("  ", 1)
        if not name.startswith(("MJ/", "GJ/", "code/")):
            continue
        require(digest(prior / name) == token, "corrupted prior file " + name)
        files[name] = prior / name
    old = files["MJ/NOTICE.txt"].read_text(encoding="utf-8")
    labels = "Bunsen Mincho Duo Compact MJ / Bunsen Mincho Duo Screen MJ"
    mj = old.replace("Bunsen Mincho Duo MJ", labels).replace("0.10.0", RELEASE)
    mj = (
        mj.split("元フォント")[0]
        + """IPAmj明朝の二次輪郭を保ち、文選明朝 二面版 v0.10.0 のウェイト変化を
各点の変位に変換しました。座標は2048単位です。軽量版はヒントを省き、画面版は保持します。
"""
        + old[old.index("登録済み") : old.index("The derivative")]
        + f"""This MJ derivative and its editable master streams and development files are available at
{LINK}{STEMS["Compact"]}.zip
{LINK}{STEMS["Screen"]}.zip
{LINK}{SOURCE}.zip
Earlier variable font, training and development files
{ROOT}download/bunsen-v0.10.0/BunsenMincho-Duo-OTC-v0.10.0.zip
{ROOT}download/bunsen-v0.10.0/BunsenMincho-Duo-Sources-v0.10.0.zip
"""
    )
    files["MJ/NOTICE.txt"] = mj.encode()
    files["MJ/REPLACE.txt"] = instructions()
    gj = files["GJ/NOTICE.txt"].read_text(encoding="utf-8")
    gj = gj.replace("Bunsen Mincho GJ", "Bunsen Mincho Compact GJ / Bunsen Mincho Screen GJ").replace(
        "0.10.0", RELEASE
    )
    files["GJ/NOTICE.txt"] = (
        gj + "\nVariable weight deltas fitted to the original quadratic outlines.\n"
    ).encode()
    files[
        "code/NOTICE.txt"
    ] = f"""Scripts and local preview code only. Copyright (c) 2026 moji contributors.
SPDX-License-Identifier: MIT OR Apache-2.0
{ROOT}tag/{TAG}
MJ font software, GJ font software and Unicode data retain their separate terms.
""".encode()
    return files


def intro(v):
    if v == "Compact":
        desc = "軽量版（推奨）"
    else:
        desc = "画面版（試験版、小サイズで太さの逆転が生じることがあります）"
    return f"""文選明朝 二面版 {desc}　v{RELEASE}

BunsenMincho-Duo-{v}-VF.otc はウェイト300〜700の可変フォント2面を格納したファイルです。
1. ZIPをすべて展開して specimen.html をブラウザで開き、同梱の .otc を選択します。
   通信やインストールは不要です。太さとサイズを調整し、本文を編集できます。
   番号から文字を挿入するには MJ/sources.tsv と GJ/sources.tsv を読み込みます。
2. 常用する場合は .otc を導入し、本文に Bunsen Mincho Duo {v} MJ、
   代替に Bunsen Mincho {v} GJ を指定します。私用符号の対応は GJ/sources.tsv にあります。
   同じOTCに入っていてもアプリによっては各文字に個別の書体指定が必要です。
   コレクションが使えない環境では、次のコマンドで個別の可変TTFに分離できます。
   python compact_collection.py BunsenMincho-Duo-{v}-VF.otc --split components
3. MJはIPAフォントライセンスv1.0、GJはSIL OFL 1.1です。面間でテーブルを共有していません。
   各フォルダーにライセンスと来歴があります。MJの原版と復元方法は MJ/Original/ と MJ/REPLACE.txt、
   比較結果と検査方法は COMPACT.md と QA/、コードのライセンスは code/ にあります。

編集用データ・開発ファイル
{LINK}{SOURCE}.zip
{ROOT}tag/{TAG}
""".encode()


def package(fonts, prior, work, replay, hints, out):
    output = work / "bundle"
    qa = work / "quality"
    data = read(qa / "report.json")
    out.mkdir(exist_ok=True, parents=True)
    shared = notices(prior)
    shared["COMPACT.md"] = LAB / "COMPACT.md"
    for p in ("duo_otc.py", "compact_collection.py"):
        shared[p] = LAB / p
    for name in ("report.json", "browser.json"):
        shared[f"QA/{name}"] = qa / name
    for g in GROUPS:
        shared[f"QA/hints-{g}.json"] = hints / f"hints-{g}.json"
    shared["QA/choice.json"] = replay / "choice/choice.json"
    files = dict(shared)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        stage = Path(temp)
        html = stage / "specimen.html"
        make(output, html)
        require(read(qa / "browser.json")["html"] == digest(html), "browser test is stale")
        for v in VARIANTS:
            font = output / f"BunsenMincho-Duo-{v}-VF.otc"
            token = digest(font)
            require(
                token
                == digest(replay / "bundle" / font.name)
                == data["variants"][v]["sha256"]
                == COMPACT[v.lower() + ".otc"],
                "unverified release",
            )
            require(
                font.stat().st_size <= 128_000_000 and inspect(font) == data["variants"][v]["faces"],
                "invalid size",
            )
            pango = qa / f"Pango-{v}"
            require(
                read(pango / "layout.json")["font"] == read(qa / f"{v}-layout.json")["font"] == token,
                "QA mismatch",
            )
            proofs = {
                f"QA/{v}-Pango.json": pango / "layout.json",
                f"QA/{v}-layout.json": qa / f"{v}-layout.json",
                f"QA/{v}-collection.json": font.with_suffix(".json"),
            }
            for g in GROUPS:
                name = f"{v}-{g}-default.tsv"
                proofs["QA/" + name] = qa / name
            image = pango / "pango.png"
            files[f"QA/{v}-specimen.png"] = image
            files.update(proofs)
            write(
                out / (STEMS[v] + ".zip"),
                {
                    **shared,
                    **proofs,
                    "README.txt": intro(v),
                    font.name: font,
                    "specimen.html": html,
                    "specimen.png": image,
                },
            )
        for name in ("ipamjm.ttf", "acgjm.ttf", "duo.otc"):
            require(digest(fonts / name) == COMPACT[name], "wrong input " + name)
            files[f"fonts/{name}"] = fonts / name
        files["fonts/acgjm-OFL.txt"] = prior / "GJ/LICENSES/ACGJM-OFL.txt"
        files["fonts/IPA_Font_License_Agreement_v1.0.txt"] = (
            prior / "MJ/IPA_Font_License_Agreement_v1.0.txt"
        )
        with ZipFile(files["MJ/Original/ipamjm00601.zip"]) as orig:
            require(sha(orig.read("ipamjm.ttf")) == COMPACT["ipamjm.ttf"], "unrelated IPA archive")
            files["fonts/Readme.txt"] = orig.read("Readme.txt")
        for name in ("MJ/NOTICE.txt", "MJ/REPLACE.txt", "GJ/NOTICE.txt", "README.txt"):
            files["fonts/v0.10.0/" + name] = prior / name
        for script in (
            "compact_*.cc",
            "compact_*.h",
            "compact_*.py",
            "compact_loader.js",
            "pan_plan.py",
            "pan_curve_check.h",
            "fit_roster.py",
            "fit_compact.py",
            "fit_measures.h",
            "fit_raster.h",
            "duo_otc.py",
            "duo_otc_specimen.py",
            "check_duo_otc.py",
            "check_fit_render.py",
            "check_compact_browser.py",
            "samples/bunsen-mincho-duo-local.html",
            "COMPACT.md",
        ):
            matches = list(LAB.glob(script))
            require(matches, "missing script " + script)
            for path in matches:
                files["code/" + path.relative_to(LAB).as_posix()] = path
        save(replay, stage / "history")
        for path in (stage / "history").rglob("*"):
            if path.is_file():
                files[path.relative_to(stage).as_posix()] = path
        for sub in ("motion", "fit", "axis", "adjust-1", "adjust-6", "choice", "masters"):
            for f in (replay / sub).iterdir():
                if f.is_file() and (sub == "masters" or f.suffix != ".bgv"):
                    files[f"{sub}/{f.name}"] = f
        for g in GROUPS:
            require(digest(work / f"{g}.bgv") == digest(replay / f"masters/{g}.bgv"), "master mismatch")
            files[f"QA/{g}-axis.tsv"] = work / f"health/{g}-1-1.tsv"
        files["outputs.json"] = replay / "outputs.json"
        files["specimen.html"] = html
        files["README.txt"] = f"""Bunsen Mincho Duo Compact and Screen v{RELEASE}　可変フォントの再生成

手順・依存関係・計測条件は COMPACT.md にあります。以下はこのフォルダーから実行します。

python code/compact_recipe.py fonts build --masters masters --keep choice
python code/compact_recipe.py fonts replay --fit
python code/compact_history.py . intermediate

原版IPAmj明朝は MJ/Original/ に、置換方法は MJ/REPLACE.txt にあります。
fonts/duo.otc は v0.10.0 の BunsenMincho-Duo-VF.otc です。旧版に関する fonts/v0.10.0/ の
通知を参照するときはファイル名を読み替えてください。旧版の分割には code/duo_otc.py を使います。
MJ/sources.tsv と GJ/sources.tsv のグリフIDは旧版、軽量版、画面版で共通です。
MJ由来のフォントと開発データはIPAフォントライセンスv1.0、GJ由来はSIL OFL 1.1です。
MJ・GJ・code の各ライセンス、来歴、配布条件を参照してください。コードのライセンスは
フォントとデータには適用されません。完成版OTCと以前の開発ファイルを無償で取得できます。
{LINK}{STEMS["Compact"]}.zip
{LINK}{STEMS["Screen"]}.zip
{ROOT}download/bunsen-v0.10.0/BunsenMincho-Duo-Sources-v0.10.0.zip
""".encode()
        write(out / (SOURCE + ".zip"), files)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("fonts", "prior", "work", "replay", "hints", "out"):
        p.add_argument(name, type=Path)
    package(**vars(p.parse_args()))
