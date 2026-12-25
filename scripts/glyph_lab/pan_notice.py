"""User-facing installation, source and replacement notes."""

from pan_archive import DOWNLOAD, LAB, LINK, PREFIX, filename
from pan_font import JAPANESE
from pan_publish import VERSION

ORIGINAL = "https://moji.or.jp/mojikiban/font/"
DIGITAL = "https://www.digital.go.jp/policies/local_governments/character-specification"
SERIF = "© 2017-2024 Adobe (http://www.adobe.com/)."
SANS = "© 2014-2021 Adobe (http://www.adobe.com/), with Reserved Font Name 'Source'."
VARIATIONS = "https://www.unicode.org/ivd/data/2026-08-03/"
GJ_NAME = "Bunsen Mincho GJ"
DUO_NAME = "Bunsen Mincho Duo MJ"


def ofl_notice(style, only_gj=False, models=False):
    text = f"""Bunsen {style}{" GJ" if only_gj else ""} v{VERSION}
Copyright (c) 2026 moji contributors. {LINK}
Modified font software under SIL Open Font License, Version 1.1. See OFL.txt.
No new Reserved Font Name is declared. Upstream notices follow.
"""
    if not only_gj:
        text += """
Bunsen Pan-CJK v0.9.0 and GlyphWiki KAGE data. Copyright 2009 GlyphWiki Project.
https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.9.0
See LICENSES/GLYPHWIKI-LICENSE.txt.
Unicode character and variation sequence data. See LICENSES/UNICODE-LICENSE-V3.txt.
"""
    if not models:
        text += f"""
Additional Administrative Standard Mincho, acgjm-20260818.
Copyright (c) 2026, Digital Agency Government of Japan (https://www.digital.go.jp/),
with Reserved Font Name "GJMincho", "GJ明朝", and "追加文字行政事務標準明朝".
Used under SIL OFL 1.1. See LICENSES/ACGJM-OFL.txt.
{DIGITAL}
This is an independent modification, without government endorsement.
"""
    text += f"""
Noto Serif CJK JP. {SERIF}
Weight training. See LICENSES/NOTO-SERIF-CJK-OFL.txt.
https://github.com/notofonts/noto-cjk
"""
    if style == "Gothic" or models:
        text += f"""
Noto Sans CJK JP. {SANS}
See LICENSES/NOTO-SANS-CJK-OFL.txt.
Training used Noto and KAGE material. For individual sources see the face ledgers.
"""
        if not models:
            text += """
MJ059401 was rendered directly from https://glyphwiki.org/wiki/jmj-059401 .
GJ001567, GJ004609, GJ004630, GJ004769 and GJ004807 include revised left components from
Bunsen Gothic GJ. See the source ledger for individual component references.
"""
    elif not only_gj:
        text += """
Noto Serif CJK JP also supplies the indicated EX glyphs in sources.tsv.
MJ059401 was rendered directly from https://glyphwiki.org/wiki/jmj-059401 .
"""
    return text


def sources(style):
    if style == "Mincho":
        return """MJ　文選明朝 v0.9.0 のKAGE由来65,466字形と、GlyphWikiの jmj-059401 を直接描画した1字形。
GJ　追加文字行政事務標準明朝の9,420字形。先行検証した2,709字の輪郭を含む。
EX　文選明朝の46,169字形とNoto Serif CJK JPの4,832字形。"""
    return """MJ　文選ゴシック v0.9.0 の38,249字形、GlyphWikiの jmj-059401 を直接描画した1字形、Noto Sans CJK JPの27,217字形。
GJ　文選ゴシックの5,837字形と、追加文字行政事務標準明朝から書体を変換した3,583字形。
    うち5字は同じGJ面のにすい・さんずいを使って補正しました。
EX　文選ゴシックの45,718字形とNoto Sans CJK JPの5,283字形。
GJの書体変換には全字を照合できる正解ゴシックがないため、字形の正しさには未確認の部分がある。"""


def ofl_readme(style, variant):
    jp, key = JAPANESE[style], "bunsen-" + style.lower() + "-pancjk"
    if variant == "web":
        how = f"""ZIP全体を同じディレクトリに展開してWebサーバーから配信してください。
MJとEXは文字ごとに必要なファイルを読み込む構成です。ファイル名や相対パスを保ってください。

<link rel="stylesheet" href="./{key}.css">
<p class="{key}">通常版の見本</p>
<p class="{key}-vf" style="font-weight:550">可変版の見本</p>

ファイルをブラウザで直接開くとローカルフォントを読み込めないことがあります。
ZIPを展開したフォルダーで python -m http.server 8080 --bind 127.0.0.1 を実行し、
http://127.0.0.1:8080/specimen.html を開くとサンプルを確認できます。"""
    else:
        suffix = "-VF" if variant == "vf" else ""
        how = f"""Bunsen{style}-PanCJK{suffix}.otc をOSのフォント管理画面でインストールしてください。
通常版と可変版は同じファミリー名を使います。旧版を外し、どちらか一方を選んでください。
アプリを再起動し「{jp} MJ」「{jp} GJ」「{jp} EX」のいずれかを指定します。
欧文名は Bunsen {style} MJ、Bunsen {style} GJ、Bunsen {style} EX です。"""
    return f"""{jp} Pan-CJK　v{VERSION}

{how}

通常版はRegular 400。可変版のwght軸は300〜700で既定値は400です。
Light、Regular、Medium、SemiBold、Boldの5段階を登録しています。
3面で125,895枠。内訳は表示字形125,888、空白4、.notdef 3です。
字形数には異体字と縦書き字形を含みます。GJの私用符号は交換先でも同じ対応表を必要とします。
対応する字形を明示するときは面を個別に選んでください。行政機関の公式フォントではありません。

{sources(style)}

個々の字形の由来は sources.tsv、検査結果は manifest.json にあります。
字形の忠実度や太さの診断だけでは、全字の読みやすさや人名の正しさを保証できません。
利用条件はSIL Open Font License 1.1です。OFL.txt と NOTICE.txt もご確認ください。
{LINK}
"""


def duo_readme():
    return f"""文選明朝 二面版　v{VERSION}

MJとGJの2面を別々のOpenTypeフォントで提供します。
specimen.html をブラウザで開くと、インストール前に5種類の太さの見本を確認できます。
フォント管理画面で各フォルダーの通常版または可変版をインストールし、アプリを再起動してください。
可変版のファイル名は -VF.otf で終わります。同じ面で通常版と可変版を同時に入れると
アプリによっては選べません。通常版と可変版のどちらも標準の太さは400です。
可変版ではwghtを300〜700の範囲で指定できます。

MJ　文選明朝 二面版 MJ（{DUO_NAME}）
    IPAmj明朝006.01由来。表示字形61,349、空白10、.notdef 1。
    IPAフォントライセンスv1.0。原版と差し替え方法は MJ/Original と MJ/REPLACE.txt にあります。
GJ　文選明朝 GJ（{GJ_NAME}）
    追加文字行政事務標準明朝由来。表示字形9,420、空白1、.notdef 1。
    SIL Open Font License 1.1。文選明朝Pan-CJK v{VERSION}と共通のGJです。
    既に同版のGJを導入済みの場合、再インストールは不要です。

本文用にMJ、代替書体にGJを指定します。GJ単独の指定にも対応しています。
GJの私用符号は交換先でも対応表の一致が必要です。公的な認証を受けたフォントではありません。
各フォルダーのライセンスと出典を個別にご確認ください。二つのフォントは独立しています。
編集用ファイルは {DOWNLOAD}/{filename(PREFIX + "-Sources")} にあります。
{LINK}
"""


def replace_notice():
    return f"""文選明朝 二面版 MJ をオリジナルのIPAmj明朝に置き換える方法

1. 念のため、使用中の文書とフォント設定をバックアップしてアプリを終了します。
2. OSのフォント管理画面で「文選明朝 二面版 MJ」（{DUO_NAME}）を無効化または削除します。
   通常版と可変版の両方を確認してください。GJは独立しているため変更不要です。
3. 同じフォルダーの Original/ipamjm00601.zip を展開し、同梱のライセンスとReadme.txtを読み、
   オリジナルの ipamjm.ttf をインストールします。原版は次の配布元でも入手できます。
   {ORIGINAL}
4. アプリを再起動し、文書・段落スタイル・代替フォントを「IPAmj明朝」（IPAmjMincho）に変更します。
   原版は可変フォントではないため、ウェイト指定は標準に戻してください。
5. 字間、改行、縦書きと異体字を確認してください。原版には本版で補った8件のIVS対応がありません。

How to replace {DUO_NAME} with the Original Program
Back up documents and close the apps. Disable or uninstall both variants of {DUO_NAME}.
Extract Original/ipamjm00601.zip and install its unmodified ipamjm.ttf after reading its terms.
Restart applications, select IPAmjMincho in place of {DUO_NAME} in all document styles and
fallback settings, reset the weight to Regular, then check layout, vertical forms and IVSes.
GJ is independent and can stay installed. The original is also available from {ORIGINAL}
"""


def mj_notice():
    return f"""{DUO_NAME}　v{VERSION}
Copyright(c) Information-technology Promotion Agency, Japan (IPA), 2011-2019.
Copyright (c) 2026 moji contributors. {LINK}

Modified from IPAmj Mincho 006.01. Licensed under the IPA Font License Agreement v1.0.
See IPA_Font_License_Agreement_v1.0.txt, REPLACE.txt and Original/ipamjm00601.zip.
{ORIGINAL}

元フォントをラスタライズし、輪郭を三次曲線で再構成しました。ウェイト変位は学習済みモデルで推定しました。
OpenTypeの字形順と文字幅を引き継ぎ、TrueTypeのヒンティングを外し、座標を16,384単位に変更しました。
登録済みの異体字指定8件を既存のMJ名に対応付けました。対応表は Moji_Joho.tsv です。
Unicode IVD 2026-08-03, collection Moji_Joho. See UNICODE-LICENSE-V3.txt.
{VARIATIONS}
The weight predictor was trained using Noto Serif CJK JP. {SERIF}
The glyphs and layout in this font derive from IPAmj Mincho. All existing mappings are retained.
The derivative, editable data and additional development files are available without charge.
{DOWNLOAD}/{filename(PREFIX)}
{DOWNLOAD}/{filename(PREFIX + "-Sources")}
"""


def editable(style):
    duo = style == "Duo"
    if duo:
        relative = "Duo/MJ"
        commands = """python rebuild.py Duo/MJ --out build
python rebuild.py Mincho/GJ --out build"""
        detail = """Duo/MJ はIPAフォントライセンスv1.0の派生データです。
Mincho/GJ はSIL Open Font License 1.1の独立したフォントデータです。
Duo/MJ/development にはMJの字形順、抽出輪郭、推定値、調整後の変位と検査記録を収録しました。
各面の利用条件を分けて扱ってください。原版への置き換えは Duo/MJ/REPLACE.txt を参照してください。"""
    else:
        relative = style + "/GJ"
        commands = f"python rebuild_collection.py {style} --out build"
        detail = f"""{JAPANESE[style]}のフォントデータはSIL Open Font License 1.1で提供します。
{style}/sources.tsv に各字形の出典があります。{style}/approval.json は採用した試作の照合記録、
各面の recipe.json にはリリース本体のSHA-256とビルド設定があります。"""
    return f"""Bunsen {style} v{VERSION}　編集用ソース

{detail}

ZIPを展開し、Python 3.12の仮想環境で次を実行してください。
python -m pip install -r requirements.txt
{commands}

片面の可変版だけを生成する例
python rebuild.py {relative} --out build --variant variable

GPU、原資料の再取得、学習のやり直しは不要です。通常はファイルごとにSHA-256を照合します。
輪郭を編集した後は --edited を付けて実行します。編集時は名前、出典、配布条件もご確認ください。

outlines/index.json に字形順のブロックを記録しています。各 .json.gz はUTF-8のJSON配列です。
gid は0始まり、loops は輪郭ごとのタグ列と絶対座標列です。タグ1は曲線上の点、2は三次曲線の制御点です。
座標は1 emが16,384単位で、上方向が正です。moves は曲線上の各点の300・500・700での変位で、
400が基準です。制御点は対応する端点と一緒に動きます。regular と variable は輪郭以外の
OpenTypeテーブルです。4文字のタグを16進数に変換した名前で保存しています。

ビルド用PythonコードはMITまたはApache-2.0を選べます。code/ の通知をご覧ください。
{LINK}
"""


def specimen(style):
    page = (LAB / "release_specimen.html").read_text(encoding="utf-8")
    keys = {
        "__STYLE__": style,
        "__KEY__": style.lower(),
        "__EN__": style.upper(),
        "__JP__": JAPANESE[style],
        "__VERSION__": VERSION,
    }
    for token, content in keys.items():
        page = page.replace(token, content)
    return page
