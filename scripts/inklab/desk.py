"""Make a navigable index and source notes for whichever trials are present."""

import argparse
from base64 import b64encode
from pathlib import Path
from shutil import copyfile

from sources import ROOT, HERE
from viewer import write_page

TRIALS = [
    (
        "作字と校正",
        [
            (
                "read",
                "印字から作字",
                "印字から二つの参照部品を推定し、配置や分け方を直してKAGE原稿にする。手元の画像や手書きも使える",
            ),
            (
                "workshop",
                "一画の校正",
                "部品の置き換えと画の直し方を比べる。縦画の足を左右一緒に描いて、囲みの内白を調べる",
            ),
            (
                "proofs",
                "外字の校正台",
                "同じ一画を直した候補を明朝とゴシックで校正し、書き出し後の違いを確認する",
            ),
            (
                "finish",
                "筆端の試し刷り",
                "同じKAGE定義から、現行、学習案A・Bを描き分ける。試作外字の1点修正を画面で試し、1行の差と筆端の変更を確かめる",
            ),
            (
                "kage",
                "KAGE 校正室",
                "一つの原稿から三つの太さを試し刷り。定義の修正、異体字の差、小さな文字の内白を拡大して比べる",
            ),
            (
                "nibs",
                "筆端の実験室",
                "手本を最大64字使い、鱗の角、払いの細り方、はねの内側を学ぶ。KAGEや実際の活字と比べ、SVGやOTFに保存する",
            ),
            (
                "report",
                "一枚の研究報告",
                "同じ骨格から、自然な活字を描けるか。旧試作と新案の実物を見る",
            ),
            ("studio", "作字する", "構成式や手本を与え、SVGやフォントを手元で作る"),
            (
                "compose",
                "偏と旁を組む",
                "完成像を与えず二つの輪郭から作字。試し刷りの組版と OTF を保存する単独版",
            ),
            (
                "family",
                "一字の直しを全体に",
                "手本や修正を全体に移す。237字の原稿の選び直し、創作字の持ち込みにも対応する単独版",
            ),
            (
                "ribbons",
                "かなの画を設計する",
                "「き」から「さ」を作る。手本のどの画から傾きや太さを読んだかを見て一画ずつ直す単独版",
            ),
            (
                "syllables",
                "かなの作字室",
                "手本からかなを設計。別形・白の広さ・筆端を選び、縦組み用のフォントも作れる単独版",
            ),
            (
                "comparison",
                "同じ一字を刷り比べる",
                "固定16字から生成した633字。旧試作・復元前後・実物を比較し、方式を隠して読む",
            ),
            (
                "intervals",
                "画と余白",
                "線の太さや接触を一か所ずつ指定。周囲の線と一緒に解き直し、可変フォントを保存",
            ),
            (
                "weight",
                "太さを作る",
                "手本16字から縦横の太りと隙間を推定。曲線を直し2軸の可変フォントにする単独版",
            ),
            (
                "native",
                "部品から作字",
                "任意の構成式から輪郭を組む。用例の入替・点の編集・OTF の出力",
            ),
            (
                "forms",
                "輪郭を直す",
                "初期案と補正後を比べ、節点と制御点を編集。明朝・ゴシック各72字の単独版",
            ),
            (
                "recheck",
                "欠けた線を探す",
                "取り置いた2,048字で原字と生成結果を比べ、線や穴の消失を点検する",
            ),
            ("foundry", "手本で補字", "明朝・ゴシックの部品の用例と作字手順を指定する"),
            ("mixed", "漢字とかなを組む", "縦・横・字送りを試し、混植の違和感を探す"),
            ("check", "校正台", "穴の消失や意図しない接触を疑う字から確認し、メモを残す"),
        ],
    ),
    (
        "漢字と書体",
        [
            (
                "motions",
                "偏と冠を動かす",
                "学習した輪郭を調整。376字の明朝・ゴシック。SVG と可変フォントを保存",
            ),
            ("tree", "構成式を読む", "明朝・ゴシックの633字。部品の位置、入れ子、重ね合わせで絞る"),
            ("cast", "新しい書体の手本", "学習に使わなかった書体に残る部品の形を借りる"),
            ("roles", "偏・旁・冠・脚", "「員」「唄」など、同じ部品が位置によって変わる様子を見る"),
            ("frames", "囲む線と中の白", "部品の太さと空間を変え、囲みの中の密度を比較する"),
            ("pieces", "組み合わせの比較", "完成字から取り出した実例や単独の字で左右と上下を組む"),
            (
                "press",
                "明朝とゴシックの肉付け",
                "同じ文字の元書体を使える場合に、別書体の筆端と太さを移す",
            ),
            ("proof", "文の中で比べる", "生成した文字を見本の文字の間に置いて判断する"),
            ("bench", "記法の制約を調べる", "変体仮名286字。KAGE で目標画像を再構成する比較実験"),
        ],
    ),
    (
        "かなと筆の運び",
        [
            ("kana", "かなの輪郭", "かなを何字か指定し、ふところ、接続、曲げ方を選ぶ"),
            ("rules", "どの字を見せるか", "書体の何を知りたいかで、必要な最初の手本を変える"),
            ("marks", "濁点・半濁点", "点の位置だけでなく、本体がどう変わったかを見る"),
            ("outline", "制御点から太さを出す", "可変フォントの中間の太さを隠して測る"),
            ("sketch", "筆跡と印字", "順序を保ったまま筆跡の幅や起筆・終筆を変える"),
        ],
    ),
    (
        "古典籍の崩し字",
        [
            (
                "brush",
                "ことばを連ねる",
                "端末だけで列を生成し、縦書きの合字にする。学習済みモデル付きの単独版",
            ),
            (
                "spelling",
                "変体仮名の使い分け",
                "翻刻と手本から位置ごとに候補を予測する。任意の字を固定できる",
            ),
            (
                "linked",
                "連ねて書く",
                "一字だけ形を替えて前後を見比べる。かなと漢字を含む一列を縦書きの合字にする",
            ),
            ("jibo", "字母と字形", "48の読み、137の符号位置。実資料と描き分けた形を比べる"),
            ("columns", "一列の運び", "4字・8字の連なり。読み、字間の白、線のつながりを確かめる"),
            (
                "folio",
                "手本から起こす",
                "手元の画像で書風を指定。二冊の間の段階を作り、生成字とフォントを保存",
            ),
            (
                "books",
                "本による書風",
                "7冊、21組の手本を切り替え、別の字にどれだけ書風が残るか確かめる",
            ),
            ("pair", "前後二字", "次の一字を変えたとき、末尾やつなぎ目にどう影響するかを見る"),
            ("archive", "単字を生成", "実例から崩し方をまとめ、同じ読みの多様な形を起こす"),
            ("rare", "少数の実例", "少ない実例の文字や文字種別の違いを確かめる"),
            ("few", "未学習の字", "文字自体を隠した場合に、別ページの手本で何が補えるかを見る"),
        ],
    ),
    (
        "古活字と印影",
        [
            ("sorts", "何字で一個の活字か", "翻刻と字母を手がかりに、複数の文字を一つにつなぐ"),
            ("recurring", "同じ字の重ね合わせ", "別の刷りに共通する線を探す"),
            ("sizes", "小さく刷る", "太さの補正と細い白の残り方を確かめる"),
        ],
    ),
]


def notices(root):
    files = {}
    from serve import proof_assets

    for key in proof_assets(root):
        if not key.endswith(".txt"):
            continue
        raw = (root / key).read_text(encoding="utf-8-sig").strip()
        files.setdefault(raw, []).append(key)
    return [
        {"files": sorted(group), "text": text}
        for text, group in sorted(files.items(), key=lambda v: v[1][0])
    ]


def build(root=ROOT, include_proofs=True):
    root.mkdir(exist_ok=True, parents=True)
    base = HERE.parents[1] / "presets" / "ink-lab"
    for src, name in (
        ("index", "specimen"),
        ("report", "report"),
        ("spelling", "spelling"),
        ("motions", "motions"),
        ("recheck", "recheck"),
        ("brush", "brush"),
        ("nibs", "nibs"),
        ("kage", "kage"),
        ("finish", "finish"),
        ("read", "read"),
        ("workshop", "workshop"),
        ("proofs", "proofs"),
        ("compose", "compose"),
        ("family", "family"),
        ("syllables", "syllables"),
        ("ribbons", "ribbons"),
        ("comparison", "comparison"),
        ("weight", "weight"),
        ("intervals", "intervals"),
        ("forms", "forms"),
        ("books", "books"),
    ):
        path = base / (src + ".html")
        dest = root / (name + ".html")
        if include_proofs and path.is_file() and path.resolve() != dest.resolve():
            copyfile(path, dest)
    sections = []
    for title, trials in TRIALS:
        items = []
        for name, label, hint in trials:
            file = root / (name + ".html")
            if file.is_file():
                items.append(dict(name=name, label=label, hint=hint))
        if items:
            sections.append(dict(title=title, items=items))
    image = base / "specimen.png"
    doc = dict(
        sections=sections,
        specimen=(root / "specimen.html").is_file(),
        plate=b64encode(image.read_bytes()).decode("ascii") if image.is_file() else "",
    )
    write_page(root, "notices", notices(root))
    write_page(root, "index", doc)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--no-copy", action="store_true")
    args = p.parse_args()
    build(args.root, not args.no_copy)
