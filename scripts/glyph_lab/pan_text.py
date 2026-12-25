"""Build self-contained proofs with real Unicode layout from the tested fonts.

Subset data is for a fixed specimen only. Compare unhinted outlines, advances
and shapes to the original OTC for every retained glyph before embedding.
Private-use assignments only appear when GJ itself uses such an assignment.
"""

import argparse
import io
import json
import subprocess
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import freetype as ft
from pan_family import INPUTS
from pan_package import guard
from pan_plan import GROUPS, digest, read, store
from pan_web import directory

GJ = [7130, 6809, 8818, 7027, 6929, 6830, 7853, 1476]
EX = [1, 47, 98, 1590, 20536, 29371, 40320, 42107]
TEXT = [
    (
        "本文",
        "春の川辺",
        [
            "雨上がりの朝、川沿いの道を歩いた。古い石橋のたもとで足を止めると、雲の切れ間から青空がのぞき、欄干の影が水面に揺れていた。",
            "向こう岸の桜は、もう葉が出ている。風が吹くたびに花びらがひとひら、またひとひらと、水に落ちて流れていく。",
            "「次の橋まで行こうか」振り向くと、父は少し後ろで手帳を広げ、鉛筆で川の曲がりを写し取っていた。",
        ],
    ),
    (
        "漢字とかな",
        "文字を選ぶ",
        [
            "文選明朝　永國龍邊逢髙",
            "山川草木　天地玄黄　春夏秋冬",
            "あかつきの空、朝露の光。風の音を聞く。",
            "ガラス越しの景色とコーヒーの香り。",
            "五十音・ＡＢＣ　0123456789",
        ],
    ),
    (
        "異体字",
        "名字の字形",
        [
            "高橋　髙橋　吉田　𠮷田",
            "斎藤　齋藤　斉藤　齊藤",
            "渡辺　渡邉　渡邊　渡邊\U000e010f",
            "逢\U000e0100　逢\U000e0101　逢\U000e0102　逢\U000e0104",
            "神　神\ufe00　塚　塚\ufe00",
            "　".join(chr(0x2B9E4) + chr(0xE0100 + i) for i in range(4)),
        ],
    ),
]
LABELS = {
    "Kage": "文選明朝　KAGE版",
    "Gothic": "文選ゴシック",
    "Blend": "文選明朝　Noto併用版",
    "Flow": "文選明朝　輪郭補正版",
}
SOURCES = {
    "Kage": "MJ面の字母は文選 v0.9.0 とGlyphWikiのKAGEです。標準400から太さを変えられます。",
    "Gothic": "文選 v0.9.0 とNoto Sansを使い、GJの一部は明朝から変換しています。",
    "Blend": "MJ面のうち、対応を確かめた25,859字形にNoto Serifを使っています。",
    "Flow": "KAGE画像から学習モデルが輪郭の動きを予測し、MJ面の45,539字形に適用しました。",
}
NOTES = [
    "本文やかぎ括弧の組み方、行の濃さを見比べられます。",
    "漢字、かな、カタカナ、数字を同じウェイトで組んでいます。",
    "下から3行に異体字セレクタを使用。最終行はMJ059399〜MJ059402で、3字目にGlyphWikiの元定義を使用した明朝字形が出ます。",
    "最初の2行はGJの私用領域、続く2行はEXの文字です。明朝はどのMJ字母を選んでもGJ・EXが共通です。",
]


def samples(root):
    gj = {r["id"].upper(): r["codes"] for r in read(root / "pan/plan-GJ.json")["rows"]}
    ex = read(root / "pan/plan-EX.json")["rows"]
    seqs = {"GJ": [gj[f"GJ{i:06}"][0] for i in GJ], "EX": [ex[i]["codes"][0] for i in EX]}
    body = [
        "　".join("".join(map(chr, key)) for key in seqs[g][j : j + 4])
        for g in ("GJ", "EX")
        for j in (0, 4)
    ]
    pages = TEXT + [("GJ・EX", "行政文字と拡張漢字", body)]
    chars = {ord(c) for _, title, ps in pages for s in [title] + ps for c in s}
    dedicated = {cp for seq in seqs.values() for code in seq for cp in code}
    keys = {"MJ": set()}
    for _, title, ps in pages:
        for line in [title] + ps:
            units = []
            for cp in map(ord, line):
                if 0xE0100 <= cp <= 0xE01EF or 0xFE00 <= cp <= 0xFE0F:
                    units[-1] += (cp,)
                else:
                    units.append((cp,))
            keys["MJ"].update(q for q in units if q[0] not in dedicated)
    for g, seq in seqs.items():
        keys[g] = set(map(tuple, seq))
    guard(chars == {n for group in keys.values() for q in group for n in q}, "lost typesetting keys")
    return pages, keys


def outline(face, i):
    face.load_glyph(i, ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_BITMAP)
    g = face.glyph
    return (g.advance.x, g.metrics.vertAdvance, g.outline.points, g.outline.contours, g.outline.tags)


def retain(path, index, codes, ots):
    import uharfbuzz as hb
    from pan_layout import shape

    face = hb.Face(hb.Blob.from_file_path(str(path)), index)
    settings = hb.SubsetInput()
    settings.flags = hb.SubsetFlags.NOTDEF_OUTLINE
    settings.name_id_set.update([0, 8, 10, 13, 14, 25])
    settings.name_lang_id_set.add(0x411)
    for seq in codes:
        settings.unicode_set.update(seq)
    plan = hb.SubsetPlan(face, settings)
    f = plan.execute()
    mapped = dict(plan.old_to_new_glyph_mapping.items())
    data = f.blob.data
    with TemporaryDirectory() as d:
        temp = Path(d) / "sample.otf"
        temp.write_bytes(data)
        subprocess.run([ots, temp, temp.with_suffix(".checked")], check=True, stdout=subprocess.DEVNULL)
    old = ft.Face(str(path), index=index)
    new = ft.Face(io.BytesIO(data))
    guard(new.num_glyphs == len(mapped) and old.units_per_EM == new.units_per_EM, "invalid embedded subset")
    a, b = hb.Font(face), hb.Font(f)
    for seq in sorted(codes):
        for vertical in (False, True):
            original = shape(a, list(seq), vertical)
            after = shape(b, list(seq), vertical)
            if (
                len(original) != 1
                or 0 in original
                or any(i not in mapped for i in original)
                or [mapped[g] for g in original] != after
            ):
                raise ValueError((path.name, index, seq, vertical, original, after))
    for w in (300, 400, 500, 521, 600, 700):
        for instance in (old, new):
            instance.set_var_design_coords([w])
        for i, j in mapped.items():
            if outline(old, i) != outline(new, j):
                raise ValueError(f"different subset glyph {i} at {w}")
    return dict(
        sha256=sha256(data).hexdigest(),
        glyphs=len(mapped),
        keys=len(codes),
        data=b64encode(data).decode("ascii"),
    )


def checked_file(root, style, group, config):
    if style in ("Kage", "Gothic"):
        look = "Mincho" if style == "Kage" else "Gothic"
        folder = root / "collections" / look
        name = f"Bunsen{look}Proof-VF"
        report = read(folder / (name + ".package.json"))
        src = folder / (name + ".otc")
        guard(
            report["collection"] == digest(src)
            and report["inputs"][group] == INPUTS[look, group][0]
            and report["sha256"] in {x["sha256"] for x in config["collections"]},
            "not the selected collection",
        )
        return src, GROUPS.index(group)
    home = root / {"Blend": "libre", "Flow": "flow"}[style]
    file = home / "pan/Mincho/fonts/BunsenMinchoStudy-MJ-VF.otf"
    info = config["faces"][style]["MJ"]
    guard(group == "MJ" and info["sha"] == digest(file), "incorrect trial file")
    if style == "Flow":
        guard(info["sources"]["F"] == 45539, "different overlay")
    return file, 0


def build(root, ots):
    from pan_index import page

    web = directory(root)
    config = read(web / "comparison.json")
    guard(
        config["checked"] and config["mode"] == "variable" and len(config["collections"]) == 2,
        "no verified proofs",
    )
    passages, codes = samples(root)
    choices = ["Kage", "Gothic", "Blend"]
    if "Flow" in config["faces"]:
        choices.append("Flow")
    fonts = {}
    checks = {}
    for style in choices:
        fonts[style] = {}
        for g in GROUPS if style in ("Kage", "Gothic") else ("MJ",):
            path, index = checked_file(root, style, g, config)
            doc = retain(path, index, codes[g], ots)
            fonts[style][g] = doc.pop("data")
            checks[style + "-" + g] = doc | dict(source=digest(path), index=index)
    terms = []
    bundles = []
    for link in config["collections"]:
        file = web / link["path"]
        guard(digest(file) == link["sha256"], "different archive")
        with ZipFile(file) as z:
            for name in z.namelist():
                if name == "OFL.txt" or name.startswith("LICENSES/") or name == "NOTICE.txt":
                    value = z.read(name).decode()
                    if value not in terms:
                        terms.append(value)
        label = "Mincho" if "Mincho" in file.name else "Gothic"
        bundles.append(dict(local=label + "/" + file.name, **link))
    if len(bundles) != 2 or not terms:
        raise ValueError("missing proof documentation")
    terms.append(
        "The Blend MJ specimen also contains modified Noto Serif CJK JP drawings in place of unambiguous KAGE matches. The Flow MJ specimen, when present, uses KAGE contours adjusted by a displacement model trained with Noto Serif CJK JP. All specimen fonts carry the SIL Open Font License 1.1. No reference IPAmj font is embedded."
    )
    experiment = config.get("experiment")
    if experiment:
        path = web / experiment["path"]
        guard("Flow" in choices and digest(path) == experiment["sha256"], "unverified trial package")
        experiment = dict(local="Flow/" + path.name, **experiment)
    data = dict(
        fonts=fonts,
        text=passages,
        notes=NOTES,
        labels=LABELS,
        sources=SOURCES,
        checks=checks,
        experiment=experiment,
        variants=config.get("variants"),
        terms=terms,
        bundles=bundles,
        gj=[f"GJ{i:06}" for i in GJ],
        ex=[f"EX-{i:05}" for i in EX],
    )
    doc = Path(__file__).with_suffix(".html").read_text()
    if doc.count("/*DATA*/") != 1:
        raise ValueError("expected one font block")
    output = doc.replace(
        "/*DATA*/", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    )
    dest = web / "text"
    dest.mkdir(exist_ok=True)
    for f in (dest / "index.html", root / "collections/BunsenProof.html"):
        tmp = f.with_suffix(".new")
        tmp.write_text(output)
        tmp.replace(f)
    config["specimen"] = dict(path="text/", sha=digest(dest / "index.html"), choices=choices)
    store(dest / "check.json", dict(specimen=config["specimen"], subsets=checks))
    page(root, web)
    store(web / "comparison.json", config)
    print(config["specimen"], len(output), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--ots", type=Path, default=Path("ots-sanitize"))
    build(**vars(p.parse_args()))
