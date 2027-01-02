"""Provenance and reproducible packaging of Bunsen Mincho OFL."""

from __future__ import annotations

import csv
import json
import shutil

from noto_parts import ROOT, check, sha

from ..__main__ import archive
from ..repertoire import read_ivs, sequence
from . import VERSION, build, qa, regional, sources

NOTICES = {
    "NOTICE.txt": "6acb85ab027f2f96e48abf21237c38222b2e46ce25dcca47786426406a23c0c8",
    "OFL.txt": "5a3f9917a176e1e6e7381f2a8c9438390110a97871cf357c9dde81ac3864bd19",
    "UNICODE-LICENSE-V3.txt": "e7a93b009565cfce55919a381437ac4db883e9da2126fa28b91d12732bc53d96",
}


def copy(src, dest, digest):
    check(sha(src) == digest, f"Changed notice: {src.name}")
    dest.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(src, dest)


def notices(out, extra):
    proof = sources.HERE.parents[1] / "bunsen_gothic/proof"
    folder = out / "LICENSES"
    copy(ROOT / "OFL.txt", out / "OFL.txt", NOTICES["OFL.txt"])
    copy(
        extra / "OFL.txt",
        folder / "HENTAIGANA-OFL.txt",
        sources.supplements.DIGESTS["OFL.txt"],
    )
    copy(
        proof / "ACGJM-OFL.txt",
        folder / "ACGJM-OFL.txt",
        "a5896cf631c087b49829a6559e5f3312e3077648417f7ee40666c55e70e002cd",
    )
    copy(
        proof / "GLYPHWIKI-LICENSE.txt",
        folder / "GLYPHWIKI-LICENSE.txt",
        "abe789645f228e14d2e117769487cad0860f32e2a0b151c2ad8ef43843f5eec8",
    )
    name = "UNICODE-LICENSE-V3.txt"
    copy(sources.HERE / name, folder / name, NOTICES[name])
    copy(sources.HERE / "NOTICE.txt", out / "NOTICE.txt", NOTICES["NOTICE.txt"])


def inventory(plan, ivd, out):
    registered = read_ivs(ivd)
    labels = {}
    for k in sorted(plan.keys):
        if len(k) == 2 and k[1] >= 0xE0100:
            labels[k] = registered[k]
    with (out / "variations.tsv").open("w", encoding="utf8", newline="") as fp:
        w = csv.writer(fp, delimiter="\t", lineterminator="\n")
        w.writerow(["sequence", "registry_id", "method", "source"])
        for k, n in sorted(plan.keys.items()):
            if len(k) == 2:
                w.writerow([sequence(k), labels.get(k, "SVS"), *plan.origins[n]])


def package(out, plans, noto, folder, counts, rules, geometry):
    from . import compat

    ivd = folder / "IVD_Sequences.txt"
    notices(out, folder)
    # Document component placements and piecewise mappings.
    for name in (
        "compatibility.tsv",
        "balance-400.tsv",
        "bridges-400.tsv",
        "crowns-400.tsv",
        "shoulders-400.tsv",
        "speech-400.tsv",
        "posts-400.tsv",
        "food-400.tsv",
        "sweeps-400.tsv",
        "parts.tsv",
        "fitted.tsv",
        "parts-006.tsv",
        "regional.tsv",
        "routes.tsv",
    ):
        copy(sources.HERE / name, out / "DATA" / name, sources.TABLES[name])
    # Ship only recipes actually used by this edition.
    retained = sources.inherited_pairs()
    with (
        (sources.HERE.parent / "Serif.tsv").open(encoding="utf8", newline="") as src,
        (out / "DATA" / "parts-004.tsv").open("w", encoding="utf8", newline="") as dst,
    ):
        dst.write(next(src))
        for line in src:
            if ord(line.split("\t", 1)[0]) in retained:
                dst.write(line)
    check(
        sources.read_recipes(out / "DATA" / "parts-004.tsv") == retained,
        "Wrong inherited recipe inventory",
    )
    regional.write_index(out / "DATA" / "drawings.tsv", plans[0].drawings)
    inventory(plans[0], ivd, out / "DATA")
    qa_data = qa.validate(out / build.FONT, plans, sources.read_tables(), noto, folder)
    inputs = [
        folder / sources.CJK,
        folder / regional.EARLIER_FILE,
        folder / sources.LATIN,
        ivd,
        sources.PAIRS,
        *(folder / file for file in sources.EXTRA),
    ]
    qa_data.update(
        compatibility=compat.verify(out, folder),
        version=VERSION,
        family=build.FAMILY,
        coverage=counts,
        layout_rules=rules,
        input_sha256={path.name: sha(path) for path in inputs},
        plans=sources.TABLES,
        normalization=geometry,
    )
    (out / "QA.json").write_text(
        json.dumps(qa_data, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf8",
    )
    info = qa_data["faces"]["MJ"]
    name = build.names(0)[1]
    layout = info["layout"]
    companion = qa_data["compatibility"]
    same = qa_data["variants"]["identical_at_256px"]
    shared = "、".join(pair[0][0].split()[0] for pair in same)
    readme = f"""{name["ja"]}　{name["en"]}　{VERSION}
Regular 400　公開前の校正用

{build.FONT} に MJ面と GJ面をまとめました。
漢字・仮名・欧文は Noto Serif 系、GJ面の行政文字は追加明朝が原字です。
試作004の符号位置と異体字列はそのままに、KAGE由来の輪郭をすべて置き換えました。
二面で {qa_data["distinct_scalars"]:,} 符号位置、{info["variations"]:,} 異体字列を収録します。
符号位置には私用符号、空白と互換用ヒントを含みます。
通常は {name["ja"]} を、追加明朝の私用符号には {name["ja"]} GJ面 を指定してください。
追加明朝の9,420字はGJ番号で照合しています。

この二面版は、自治体での帳票の照合、システム間の表示試験、字形の校正を想定しています。
試験対象の業務、受領者、対応表の版を記録し、検証に必要な範囲で扱ってください。
GJ面の私用符号は暫定的です。文字を特定するにはGJ文字図形名を保存してください。
符号の解釈を共有していない相手には、私用符号だけの文字列を渡さず、図形名を併記し、
必要に応じて字形を確認できる画像やフォントを埋め込んだPDFを用いてください。
行政事務標準文字テクニカルレポート（デジタル庁）第2～4章も参照してください。
https://www.digital.go.jp/policies/local_governments/character-specification
これは暫定符号の運用上の案内です。フォントのライセンスに追加の条件を設けていません。

既存の文選明朝とは異なるフォント名です。英数字や約物の字送りは旧試作と変わります。

IPAmj明朝の既定字形に近づけたい場合は {companion["filename"]} を選べます。
この単体フォントはMJ面だけを収録し、異体字セレクタを付けない場合の既定字形を
{companion["changed_defaults"]}字で変更します。対応するMJ番号は DATA/compatibility.tsv にあります。
異体字列・輪郭・字送りはコレクションのMJ面と共通です。GJ面はコレクションに含まれます。

MJ面はJIS X 0213の漢字10,050字、変体仮名など286字を含みます。
結合用{layout["combining_pup"]}組と濁音{layout["voiced_kana"]}組、縦組み{layout["vert"]}件、旧JIS字形切替{layout["jp90"]}件を収録します。
256pxで同じ形になる異体字が{len(same)}組あります（{shared}）。
とくに9〜10pxの白黒表示では、ほかの異体字も区別を失う場合があります。
画の接触や旧字・人名の字形は、実際の原資料と照合してください。
この試作は行政上の正しさや全字の目視校正を保証しません。

DATA/Serif.tsv に符号位置、異体字列、別名と出典をグリフ単位で記録しています。
DATA/parts-004.tsv・parts.tsv は元の Noto Serif CJK の輪郭番号と移動量です。
fitted.tsv は部分ごとに幅を変えた組み合わせです。
位置の微調整 shift(x,y) は4,096分の1 em、部品移動は1,000分の1 emです。
fitted.tsv の knots は元座標と移動先の組です。x は左端から、y は上端から測ります。
DATA/regional.tsv は地域別の字形と人名用の個別調整、routes.tsv は従来の字形の対応です。
DATA/parts-006.tsv は地域別の元字、CID、輪郭、位置と幅の調整を記録しています。
Serif.tsv の「筆画調整」は、部品を配置した後に縦画をつなぐなどの調整をした字です。
調整前の部品は parts-006.tsv に、変更手順は生成コードの stems.py にあります。
detail は画をつなぐ、折れを作るなど、個別の手順で作字した字形です。
元字と加工内容は Serif.tsv、個々の手順は生成コードを参照してください。
DATA/drawings.tsv は regional.tsv の region が name または detail の場合に、
region と source の組から生成コードのファイル名（拡張子を除く）を引く索引です。
DATA/*-400.tsv の線幅や筆画の補正は、Regular 400の指定の輪郭だけに適用します。
version は元の Noto Serif CJK の版です。1.001 と 2.003 で同じ CID が異なる字を指すことがあります。
JP は日本、SC は中国大陸、TC は台湾、HK は香港、KR は韓国向けの Noto Serif CJK です。
星印の部品は単独字のすべての輪郭を使い、knots に沿って幅や高さを合わせました。
slot は同じ字に使った部品の順番です。x・y は各部品の移動、dx・dy は字全体の微調整です。
xy は横と縦の調整を / で区切ります。E01… は Noto 日本向けの異体字セレクタです。
異体字の組み直しには、同じ文字に対応する元の Noto の一部をそのまま使う場合があります。
DATA/unencoded.tsv は縦書き専用形など、DATA/variations.tsv は異体字登録番号です。
QA.json に入力のSHA-256、検査範囲と集計があります。

コレクションと単体フォントはともにSIL Open Font License 1.1で配布できます。
著作権と予約名はNOTICE.txtとLICENSES、利用条件はOFL.txtを参照してください。
"""
    (out / "README.txt").write_text(readme, encoding="utf8")
    archive(out)
