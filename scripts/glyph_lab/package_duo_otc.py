"""Supplement to v0.10.0. Repackage the same separately licensed faces as OTCs."""

import argparse
from pathlib import Path

from duo_otc import FACES, HASHES, digest, name, require, verify
from pan_archive import DOWNLOAD, LAB, LINK, PREFIX, ROOT, Bundle, encode, filename
from pan_plan import read
from pan_release_manifest import DUO_TERMS, SUMS, checksums

STEM = PREFIX + "-OTC"
INPUT = "c87188372ef55a7d6cd83725951958d5a51504adefbac8fa9832185b3675bd73"
README = f"""文選明朝 二面版　v0.10.0　OpenType Collection
Bunsen Mincho Duo　MJ + GJ

1. specimen.html で5ウェイトの見本を切り替えられます。
   specimen.png は可変版OTCをPangoで読み込み、本文・異体字・GJを1行に組んだ例です。
2. 各面の利用条件を確認し、OSのフォント管理画面で以下のどちらか1本をインストールします。
   BunsenMincho-Duo-VF.otc　可変版（wght 300〜700、既定値400）
   BunsenMincho-Duo.otc　　 通常版（Regular 400）
   同じ名前のOTF版やPan-CJK版の文選明朝GJと重複してインストールしないでください。
3. アプリを再起動し、本文に「文選明朝 二面版 MJ」、代替フォントに「文選明朝 GJ」を
   指定します。アプリによってはGJ文字に書体を明示してください。OTCや可変フォントを扱えない
   アプリでは下記の分離手順を使うか、OTF版を選んでください。
   GJの私用符号を交換する際は、相手方と対応表を確認してください。

1つのファイルに、独立した2書体を収録しています。EXは含みません。
各書体が独自の文字対応、輪郭、組版情報、ライセンス表記を持ち、テーブルを共有しません。
OTCを再配布する場合は両書体の利用条件を確認し、通知と原版への差し替え手順も添付してください。

第0面　文選明朝 二面版 MJ / Bunsen Mincho Duo MJ　表示字形61,349
IPAmj明朝 006.01 をもとに再構成した派生フォントです。
IPAフォントライセンスv1.0が適用されます。利用にあたっては同ライセンスへの同意が必要です。
MJ/IPA_Font_License_Agreement_v1.0.txt、MJ/NOTICE.txt、MJ/REPLACE.txt をご確認ください。
MJ/Original/ipamjm00601.zip は改変していない原版です。追加の開発ファイルは下記のソースZIPで提供します。

第1面　文選明朝 GJ / Bunsen Mincho GJ　表示字形9,420
追加文字行政事務標準明朝をもとにした独自の改変版です。
GJはSIL Open Font License 1.1で提供します。GJ/OFL.txt と GJ/NOTICE.txt をご確認ください。
本OTCは公的機関の公式フォントではありません。

The two independent fonts retain their respective terms. The MJ face is a derivative
of IPAmj Mincho under IPA Font License Agreement v1.0. The GJ face is licensed
under SIL Open Font License 1.1. No tables or outlines are shared across the faces.
See MJ/ and GJ/ for the corresponding notices and license texts.

分離と再生成（Python 3.10以降、追加のパッケージは不要）
python duo_otc.py split BunsenMincho-Duo.otc --out components
python duo_otc.py split BunsenMincho-Duo-VF.otc --out components
python duo_otc.py pack components --out rebuilt
python duo_otc.py check rebuilt/BunsenMincho-Duo-VF.otc

元のOTFをバイト単位で復元できます。pack は配布OTFの展開先と編集用ソースから再生成した
build ディレクトリにも対応します。収録するOTFのSHA-256を検証し、異なる版の混入を防ぎます。
duo_otc.py のコードはMITまたはApache-2.0です。code/ の通知をご確認ください。
QA/ に組版、描画、フォント名とライセンス、輪郭の検査結果があります。
LinuxのPangoでMJの本文にGJ全9,420字形を1文字ずつ挟み、通常版および可変版の5段階で
GJに切り替わり、MJに戻ることを確認しました。OTC単独とシステムの既存フォントも読める
環境での検査です。WindowsとmacOSは未確認です。

OTF版
{DOWNLOAD}/{filename(PREFIX)}
編集用ソースとMJ開発ファイル
{DOWNLOAD}/{filename(PREFIX + "-Sources")}
{LINK}
"""

REPLACE = """文選明朝 二面版 MJ をオリジナルのIPAmj明朝に差し替える方法（OTC版）

1. 文書と設定を保存し、アプリを終了します。
2. GJを残すときは先にZIPを展開した場所で、利用中の版に合ったコマンドを実行します。
   python duo_otc.py split BunsenMincho-Duo-VF.otc --out components
   python duo_otc.py split BunsenMincho-Duo.otc --out components
   OTF版のZIPからGJだけを取得しても構いません。
3. OSのフォント管理画面で文選明朝 二面版のOTCを無効化または削除します。両面が外れます。
   GJを引き続き使うときは components/GJ/ のうち使っていた版のOTFをインストールします。
4. このファイルと同じフォルダーにある Original/ipamjm00601.zip を展開します。
   ライセンスとReadme.txtを確認し、オリジナルの ipamjm.ttf をインストールします。
   https://moji.or.jp/mojikiban/font/ からも原版を入手できます。
5. アプリを再起動し、文書で「文選明朝 二面版 MJ」を「IPAmj明朝」に変更します。
   ウェイトを標準に戻し、改行、縦組み、異体字を確認します。原版は可変フォントではなく、
   二面版で追加した8件のIVSには対応していません。

How to replace the MJ face with the Original Program
Save your work and close applications. To keep GJ, first run the appropriate split
command above or use the standalone GJ from the Duo OTF release. Disable or uninstall
the entire OTC. Reinstall GJ separately if desired. Unzip Original/ipamjm00601.zip,
read the enclosed terms and install the unmodified ipamjm.ttf. Restart applications,
select IPAmjMincho in place of Bunsen Mincho Duo MJ and reset the weight to Regular.
Check vertical layout, line breaks and variation sequences. The original font can
also be obtained from https://moji.or.jp/mojikiban/font/ .
"""


def package(source, root, out):
    require(digest(source / SUMS) == INPUT, "unrecognized Duo release")
    sums = checksums((source / SUMS).read_text(encoding="utf-8"))
    bundle = Bundle(
        STEM, "duo-otc", "Mincho", "both", "MJ and GJ as independent faces in Regular and variable OTCs"
    )
    for file, token in sums.items():
        if file in ("README.txt", "manifest.json", "MJ/REPLACE.txt") or file.endswith(".otf"):
            continue
        bundle.add(file, source / file, token)
    bundle.add("README.txt", README)
    bundle.add("MJ/REPLACE.txt", REPLACE)
    bundle.add("duo_otc.py", LAB / "duo_otc.py")
    for key in ("LICENSE-MIT", "LICENSE-APACHE"):
        bundle.add("code/" + key, ROOT / key)
    bundle.add(
        "code/NOTICE.txt",
        "duo_otc.py only. Copyright (c) 2026 moji contributors.\nSPDX-License-Identifier: MIT OR Apache-2.0\n"
        + LINK
        + "\n",
    )
    collections = {}
    for variant in HASHES:
        path = root / "collections" / name("collection", variant)
        record = verify(path, variant)
        checked = read(root / f"{variant}.json")
        layout = read(root / "preview" / variant / "layout.json")
        require(
            path.name == checked["file"] and record["sha256"] == checked["sha256"] == layout["font"],
            "mismatched verification",
        )
        weights = [400] if variant == "regular" else [300, 400, 500, 600, 700]
        require(
            [r[0] for r in layout["rows"]] == weights
            and layout["gj_sources"] == sums["GJ/sources.tsv"]
            and layout["gj_per_weight"] == 9420,
            "missing Pango proof",
        )
        for idx, group in enumerate(FACES):
            part = checked["faces"][group]
            require(
                part["index"] == idx
                and part["ots"] == "passed"
                and part["weights"] == weights
                and all(part[k] == v for k, v in record["faces"][group].items())
                and part["keys"] == (66063 if group == "MJ" else 9422)
                and part["glyph_count"] == (61360 if group == "MJ" else 9422)
                and part["shaping_cases"] == 2 * part["keys"] * len(weights)
                and part["rendering_cases"] == 2 * part["glyph_count"] * len(weights),
                "incomplete readback",
            )
        bundle.add(path.name, path, record["sha256"])
        bundle.add(f"QA/OTC-{variant}.json", encode(checked))
        bundle.add(f"QA/Pango-{variant}.json", encode(layout))
        collections[variant] = dict(file=path.name, **record)
    bundle.add(
        "specimen.png",
        root / "preview/variable/pango.png",
        digest(LAB / "samples/bunsen-mincho-duo-otc.png"),
    )
    path = bundle.write(
        out,
        dict(
            font_licenses=DUO_TERMS,
            collections=collections,
            face_order=list(FACES),
            source_package=filename(PREFIX),
            development_package=filename(PREFIX + "-Sources"),
            shared_tables=0,
        ),
    )
    path.with_suffix(".zip.sha256").write_text(f"{digest(path)}  {path.name}\n", encoding="ascii")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for field in ("source", "root", "out"):
        p.add_argument(field, type=Path)
    package(**vars(p.parse_args()))
