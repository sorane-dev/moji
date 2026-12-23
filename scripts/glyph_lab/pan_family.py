"""Pack the six specifically reviewed VF files into two local three-face OTCs.

The MJ face of Mincho is always the KAGE edition. Font names distinguish
these local collections from installed editions. Apart from names and the
head checksum, every input table must survive unchanged. No PDF extraction,
trial IPAmj font or fit metric is available to the packer.
"""

import argparse
import io
import json
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import freetype as ft
from fontTools.ttLib import TTFont
from motion_teacher import SOURCE_SHA
from pan_direct import GID, MODEL_SHA, NAME
from pan_font import JAPANESE, prefix
from pan_index import provenance
from pan_package import RELEASE_SHA, archive, guard, licenses, metadata
from pan_plan import FILES, GROUPS, SIZES, digest, reach, read, sources, store, vertical
from pan_targets import targets
from pan_teacher import SANS_BASE, SANS_SHA

# Fail closed if a sibling or comparison face is inadvertently supplied.
# Pins are of the reviewed full OTFs, not mutable preview manifests.
INPUTS = {
    ("Mincho", "MJ"): (
        "ea32896543304d65e731f441752d37326138402857b63a4ff90170e191fda829",
        dict(K=65466, D=1, N=1, B=3),
    ),
    ("Mincho", "GJ"): (
        "74d3328ce826fd0510f9d524c0cfa1804b1d74ad1c0923c074c97298f03ec8b5",
        dict(G=9420, N=1, B=1),
    ),
    ("Mincho", "EX"): (
        "98e68a13bced385496cd6c0c55de7e669cf2623311563abefe1ef87883c04ed5",
        dict(K=46169, R=4832, N=1),
    ),
    ("Gothic", "MJ"): (
        "ac8179ae81be09b27928160b2e3b5dc533fb809aaa6f5dcd7e56ab8e4513e8d4",
        dict(K=38250, S=27217, N=1, B=3),
    ),
    ("Gothic", "GJ"): (
        "65b5be12d96019dd890c4c6d86726a930424bc1f7a815cb28ac1037150347162",
        dict(K=5837, T=3583, N=1, B=1),
    ),
    ("Gothic", "EX"): (
        "8d36a3919f4e4e7207e4ceb84c86b10cdcae0d33e4d5f6473099581173960d00",
        dict(K=45718, S=5283, N=1),
    ),
}
REFS = {
    "R": "NotoSerifCJKjp-VF-wght400",
    "S": "NotoSansCJKjp-Regular",
    "G": "acgjm-20260818",
    "T": "acgjm-20260818-style-transfer",
    "N": ".notdef",
    "B": "space",
}
GOTHIC_RELEASE = "cf81fca10cdf45736effaac255fc8340fcc8e53659671bf42a433de4016311af"
GJ_LICENSE = "e988fdd6957ac9d726706ec5ccc37f2ffcfbfe027a02e2e2b6ae3686f205da77"
GJ_SOURCE = "b016e08a994158adfe5a89cd7a3e893986fb10e24b1239a0e971ceaf74583ee2"
SANS_LICENSE = "6a73f9541c2de74158c0e7cf6b0a58ef774f5a780bf191f2d7ec9cc53efe2bf2"
SERIF_MAP = "47a1bc885d67ae137f9f4ed6da2e560f893612f1fdd70439d758ef744bf9ec77"
SANS_MAP = "7fccba196feee8c4e97267ef72470f886f33893709809217d095409b3ef01858"
SANS_MODEL = "88d76b1c4026ed200ab75485056fd75928cfd746dfb5b6415d2f064c0a315efd"
GJ_MODEL = "551e520472d95484aeae70cb483ff49a951adcaeb3f018b64316806a45e9e6c1"
PACKER = Path("target/release/moji-kage")


def home(root, style, g):
    return root / "kage" if (style, g) == ("Mincho", "MJ") else root


def source_path(root, style, g):
    return home(root, style, g) / "pan" / style / "fonts" / (prefix(style, g) + "-VF.otf")


def family(style, g):
    return f"Bunsen {style} Proof {g}"


def validate_face(root, style, g):
    folder = home(root, style, g)
    file = source_path(root, style, g)
    info = read(file.with_suffix(".json"))
    allowed, totals = INPUTS[style, g]
    guard(
        info["sha"] == allowed == digest(file)
        and info["plan"] == digest(folder / f"pan/plan-{g}.json")
        and info["count"] == SIZES[GROUPS.index(g)]
        and not info["sample"]
        and info["variable"]
        and info["style"] == style
        and info["group"] == g,
        "unreviewed face",
    )
    plan = read(folder / f"pan/plan-{g}.json")
    check = read(file.with_suffix(".layout.json"))
    # Slot 0 is .notdef. The others include spaces and vertical forms.
    n = info["count"] - 1 - totals.get("B", 0)
    guard(
        check["sha256"] == allowed
        and check["ref"] == FILES[style][1]
        and not check["changed"]
        and not check["unresolved"],
        "unverified lookup",
    )
    variants = read(file.with_suffix(".variants.json"))
    guard(
        variants["font"] == allowed
        and not variants["collapsed"]
        and variants["tested"] == {"MJ": 16962, "GJ": 0, "EX": 243}[g],
        "unverified variants",
    )
    base = folder / "pan" / style / g
    for edit, token in info["edits"].items():
        guard(digest(base / edit / "index.json") == token, "changed overlay")
    axis = read(base / "passed/report.json")
    cfg = axis["config"]
    original = digest(file.with_name(prefix(style, g) + ".otf"))
    guard(
        cfg["source"] == original
        and cfg["font"] == allowed
        and cfg["tool"] == digest(folder / "pan/pan_verify")
        and cfg["geometry"] == cfg["step"] == 1
        and axis["count"] == info["count"]
        and axis["visible"] == n
        and axis["positions"] == n * 401
        and not axis["errors"],
        "unverified weight range",
    )
    guard(
        axis["slices"] and all(digest(base / "passed" / k) == h for k, h in axis["slices"].items()),
        "modified range evidence",
    )
    report = dict(
        family=family(style, g),
        input=allowed,
        regular=original,
        volume=g,
        count=info["count"],
        ink=n,
        plan=info["plan"],
        adjustments=info["edits"],
        tested_pairs=variants["tested"],
        equal_pairs_128=len(variants["same128"]),
        layout=check["counts"],
        positions=axis["positions"],
        cosmetic_flags=axis["flags"],
        sources=totals,
        model=MODEL_SHA if style == "Mincho" else SANS_MODEL,
    )
    if g == "GJ" and style == "Mincho":
        lock = read(file.with_suffix(".locked.json"))
        manifest = read(root.parent / "lab2/proof-vertex13/manifest.json")
        guard(
            lock["font"] == allowed
            and lock["matched"]
            and lock["checked"] == 2709 * 401
            and lock["count"] == 2709
            and lock["filtered_count"] == 2706
            and manifest["source_font_hash"] == FILES["gj"][1]
            and manifest["source_notice"] == GJ_LICENSE,
            "changed GJ source",
        )
        report.update(approved=lock, approved_model=GJ_MODEL)
    if g == "MJ" and style == "Mincho":
        _, review, _ = metadata(folder, True)
        report["registration"] = review["evidence"]["registration"]
        roles = "".join(
            "N" if r["gid"] == 0 else "B" if r["source"] == "space" else "D" if r["gid"] == GID else "K"
            for r in plan["rows"]
        )
    else:
        roles = provenance(root, style, g, info)
    guard(Counter(roles) == totals, "unexpected source totals")
    return plan, info, roles, report


def sources_for_face(root, style, g, plan, info, roles):
    # Encode complete scalar/variation sequence keys, including the GJ
    # private-use assignments. The other volume's slot number is not a key.
    if style == "Gothic":
        alt = targets(root, g, info["edits"])
    elif g == "EX":
        alt = {r["gid"]: r["ref"] for r in read(root / "pan/serif-targets.json")["EX"]}
    else:
        alt = {}
    guard(set(alt) == {i for i, c in enumerate(roles) if c in "SR"}, "changed Noto GIDs")
    vert = {val: key for key, val in plan["vertical"].items()}
    for i, (tag, row) in enumerate(zip(roles, plan["rows"], strict=True)):
        guard(i == row["gid"], "unexpected GID")
        if tag == "K":
            where, key = f"Bunsen{style}-0.9.0-{g}", i
        elif tag == "D":
            guard(i == GID and (style, g) == ("Mincho", "MJ"), "unapproved direct route")
            where, key = "GlyphWiki", NAME
        else:
            where = REFS[tag]
            key = alt[i] if tag in "SR" else row["ref"] if tag in "GT" else ""
        name = row["id"].upper() if g == "GJ" and tag not in "BN" else ""
        codes = " | ".join(" ".join(f"U+{c:04X}" for c in seq) for seq in row["codes"])
        yield f"{g}\t{i}\t{codes}\t{vert.get(i, '')}\t{name}\t{where}\t{key}\n"


def rename(file, dest, style, g):
    """Give all faces unique, non-reserved names. No contour recompilation."""
    with TTFont(file, lazy=True, recalcTimestamp=False, recalcBBoxes=False) as f:
        table = f["name"]
        old = table.getDebugName(1)
        new = family(style, g)
        jp = f"{JAPANESE[style]} 見本 {g}"
        ps = new.replace(" ", "")
        prior = old.replace(" ", "")
        for rec in table.names:
            if rec.nameID not in (1, 3, 4, 6, 25) and rec.nameID < 256:
                continue
            label = rec.toUnicode()
            if rec.nameID in (1, 4):
                label = (jp if rec.langID == 0x411 else new) + (" Regular" if rec.nameID == 4 else "")
            else:
                label = label.replace(prior, ps)
            rec.string = label.encode(rec.getEncoding())
        own = table.getDebugName(0)
        if "GlyphWiki" not in own:
            own += " Glyph data: Copyright 2009 GlyphWiki Project."
        table.setName(own, 0, 3, 1, 0x409)
        table.setName(
            f"Local variable proof. {g} volume. See sources.tsv, NOTICE.txt and OFL.txt. "
            "Not an official government font.",
            10,
            3,
            1,
            0x409,
        )
        f.save(dest)


def normalized(tag, table):
    if tag == "head":
        return table[:8] + b"\x00" * 4 + table[12:]
    return table


def verify_tables(src, collection, index, style, g):
    with TTFont(src, lazy=True) as a, TTFont(collection, fontNumber=index, lazy=True) as b:
        guard(set(a.reader.keys()) == set(b.reader.keys()), "table list changed")
        for key in a.reader.keys():
            if key != "name":
                guard(
                    normalized(key, a.reader[key]) == normalized(key, b.reader[key]),
                    f"{key} changed in collection",
                )
        name = b["name"].getDebugName
        guard(
            name(1) == family(style, g)
            and name(25) == family(style, g).replace(" ", "")
            and "GlyphWiki" in name(0)
            and "SIL OPEN FONT LICENSE" in name(13).upper()
            and name(14) == "https://openfontlicense.org/"
            and b["OS/2"].fsType == 0,
            "bad collection names",
        )
        (axis,) = b["fvar"].axes
        guard(
            (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue) == ("wght", 300, 400, 700)
            and [i.coordinates["wght"] for i in b["fvar"].instances] == [300, 400, 500, 600, 700]
            and all(name(i.postscriptNameID).startswith(name(25) + "-") for i in b["fvar"].instances),
            "unexpected axis or instance names",
        )
        lookup = reach(a)
        guard(reach(b) == lookup and vertical(a) == vertical(b), "encoding changed")
        return lookup


def check_collection(root, style, collection, entries, ots):
    import uharfbuzz as hb
    from pan_layout import shape

    # Test the finished OTC through independent consumers, not merely a
    # list of inputs. Every lookup is visited in both writing directions.
    blob = hb.Blob.from_file_path(str(collection))
    with TemporaryDirectory() as tmp:
        for index, g in enumerate(GROUPS):
            original = source_path(root, style, g)
            lookup = verify_tables(original, collection, index, style, g)
            target = Path(tmp) / "sanitized.otf"
            subprocess.run([ots, collection, target, str(index)], check=True)
            probe = ft.Face(str(collection), index=index)
            guard(
                probe.num_faces == 3
                and probe.num_glyphs == SIZES[index]
                and probe.family_name.decode() == family(style, g),
                "FreeType family mismatch",
            )
            for w in (300, 400, 531, 700):
                probe.set_var_design_coords([w])
                probe.load_glyph(SIZES[index] - 1, ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_SCALE)
                guard(probe.glyph.outline.n_points > 0, "empty last glyph")
            combined = hb.Font(hb.Face(blob, index))
            single = hb.Font(hb.Face(hb.Blob.from_file_path(str(original))))
            guard(
                combined.face.glyph_count == SIZES[index] and combined.face.upem == 16384,
                "wrong collection index",
            )
            for face in (combined, single):
                face.set_variations({"wght": 531})
            for key in lookup:
                for vertical_mode in (False, True):
                    guard(
                        shape(combined, list(key), vertical_mode)
                        == shape(single, list(key), vertical_mode),
                        "different shaping in collection",
                    )
            entries[g]["lookup_pairs"] = 2 * len(lookup)
            print("verified", style, g, len(lookup), flush=True)


def prepare(root, style, folder, ots):
    import uharfbuzz as hb

    folder.mkdir(exist_ok=True, parents=True)
    collection = folder / ("Bunsen" + style + "Proof-VF.otc")
    guard(
        digest(sources(root)[style]) == FILES[style][1] and digest(sources(root)["gj"]) == FILES["gj"][1],
        "changed public typeface",
    )
    source_info = io.StringIO()
    source_info.write("face\tgid\tsequences\tvertical_for_gid\tgj_name\tsource\tkey_or_gid\n")
    entries = {}
    with TemporaryDirectory(dir=folder) as tmp:
        work = Path(tmp)
        inputs = []
        for g in GROUPS:
            plan, info, roles, entries[g] = validate_face(root, style, g)
            source_info.writelines(sources_for_face(root, style, g, plan, info, roles))
            dest = work / (g + ".otf")
            rename(source_path(root, style, g), dest, style, g)
            inputs.append(dest)
        temp = work / collection.name
        subprocess.run([PACKER, "pack-otc", "--out", temp, *inputs], check=True)
        check_collection(root, style, temp, entries, ots)
        temp.replace(collection)
    raw = source_info.getvalue().encode()
    guard(raw.count(b"\n") == sum(SIZES) + 1, "missing source keys")
    tsv = folder / "sources.tsv"
    tsv.write_bytes(raw)
    report = dict(
        style=style,
        collection=collection.name,
        sha256=digest(collection),
        mapping=digest(tsv),
        shaper=hb.version_string(),
        evidence=entries,
        packer=digest(PACKER),
        release=FILES[style][1],
        acgjm=FILES["gj"][1],
    )
    store(folder / "collection.json", report)
    return collection, report, raw


def attest(root, style):
    from prepare import SOURCES
    from weight import master_files

    pan = root / "pan"
    lab = root.parent / "lab2"
    teacher = lab / "motion/teacher"
    archive_path = root / "source/BunsenMincho-PanCJK-OTC-v0.9.0.zip"
    gj = root / "originals/gj-reference-font/acgjm-20260818.zip"
    guard(
        digest(gj) == GJ_SOURCE
        and digest(root / "proof2706/OFL.txt") == GJ_LICENSE
        and digest(root / "acgjm.ttf") == FILES["gj"][1],
        "unknown administrative font",
    )
    with ZipFile(gj) as z:
        (key,) = [k for k in z.namelist() if k.endswith("/OFL.txt")]
        guard(z.read(key) == (root / "proof2706/OFL.txt").read_bytes(), "GJ license mismatch")
    entries = licenses(archive_path, teacher / "LICENSE")
    entries["LICENSES/ACGJM-OFL.txt"] = (root / "proof2706/OFL.txt").read_bytes()
    stamps = dict(gj=GJ_SOURCE, source=RELEASE_SHA)
    masters = master_files(lab / "noto")
    if style == "Mincho":
        general = read(lab / "motion/projected-16384/manifest.json")
        original = read(lab / "motion/fit-16384/manifest.json")
        guard(
            digest(lab / "motion/projected/epoch-026.bpk") == MODEL_SHA
            and digest(lab / "motion/spatial/epoch-026.bpk") == GJ_MODEL
            and digest(teacher / "NotoSerifCJKjp-VF.otf") == SOURCE_SHA == general["teacher"]
            and digest(pan / "serif-targets.json") == SERIF_MAP
            and read(pan / "serif-targets.json")["info"]["source"] == SOURCE_SHA
            and original["source"] == general["source"] == digest(lab / "noto/train/manifest.json")
            and {str(w): digest(p) for w, p in masters.items()} == original["fonts"],
            "different Mincho model inputs",
        )
        stamps.update(
            noto_serif_vf=SOURCE_SHA, noto_serif_masters=original["fonts"], ex_selection=SERIF_MAP
        )
    else:
        archive_path = root / "source/BunsenGothic-PanCJK-OTC-v0.9.0.zip"
        guard(digest(archive_path) == GOTHIC_RELEASE, "different Gothic release")
        with ZipFile(archive_path) as z:
            for name in ("OFL.txt", "LICENSES/GLYPHWIKI-LICENSE.txt", "LICENSES/UNICODE-LICENSE-V3.txt"):
                guard(z.read(archive_path.stem + "/" + name) == entries[name], "unexpected Gothic terms")
        sans = pan / "sources/sans"
        guard(
            digest(sans / "LICENSE") == SANS_LICENSE
            and digest(sans / "NotoSansCJKjp-VF.otf") == SANS_SHA
            and digest(pan / "gothic-targets.json") == SANS_MAP
            and digest(root / "originals/noto-sans-cjk-jp/NotoSansCJKjp-Regular.otf") == SANS_BASE
            and read(pan / "training-Gothic-16384/manifest.json")["teacher"] == SANS_SHA
            and digest(pan / "model-gothic/epoch-026.bpk") == SANS_MODEL,
            "different Gothic data",
        )
        entries["LICENSES/NOTO-SANS-CJK-OFL.txt"] = (sans / "LICENSE").read_bytes()
        from pan_replay import DATA

        replay = read(pan / "evidence/replay.json")
        guard(
            replay["n"] == 31459
            and replay["kage"] == DATA
            and len(replay["masks"]) == 7
            and digest(lab / "train.json") == DATA
            and all(digest(lab / "train" / k) == v for k, v in replay["masks"].items())
            and replay["noto"]
            == sorted([digest(masters[400]), digest(SOURCES / "fonts/NotoSansCJK-Regular.ttc")]),
            "incomplete KAGE replay",
        )
        methods = read(pan / "Gothic/GJ/transfer/meta.json")["models"]
        found = {
            spec["name"]: spec["sha256"] for v in methods.values() for _, spec in v.get("members", [(1, v)])
        }
        guard(
            len(found) == 4
            and found == {k: steps[0]["checkpoint"] for k, steps in replay["models"].items()},
            "unverified GJ conversion model",
        )
        stamps.update(
            source=GOTHIC_RELEASE,
            noto_sans_vf=SANS_SHA,
            noto_sans=SANS_BASE,
            selection=SANS_MAP,
            style_training=replay,
        )
    return entries, stamps


def documentation(style, report):
    gothic = style == "Gothic"
    k = report["evidence"]["MJ"]["equal_pairs_128"]
    lines = (
        "MJ面は文選ゴシックの38,250字形とNoto Sans CJK JPの27,217字形を使いました。\n"
        "GJ面は文選ゴシックの5,837字形と、追加文字行政事務標準明朝をゴシックに変換した3,583字形です。\n"
        "EX面は文選ゴシックの45,718字形とNoto Sans CJK JPの5,283字形です。\n"
        "GJゴシックには照合できる全字の正解書体がないため、変換の正確さは未確定です。"
        if gothic
        else "MJ面は文選明朝 v0.9.0 のKAGE由来65,466字形とGlyphWikiの直接描画1字形です。\n"
        "MJ059401は元の定義 jmj-059401 を使い、MJ059402との重複を解消しました。\n"
        "GJ面の9,420字形は追加文字行政事務標準明朝から作成しました。先行試作2,709字の輪郭は全整数ウェイトで一致します。\n"
        "EX面は文選明朝の46,169字形とNoto Serif CJK JPの4,832字形です。"
    )
    names = "、".join(family(style, g) for g in GROUPS)
    explanation = f"""{JAPANESE[style]} 見本　可変フォント・ローカル試作

{report["collection"]} には、次の3書体をこの順で収録しています。
{names}

対応アプリでそれぞれの書体を選択してください。3面は個別のフォントとして見えます。
アプリが代替書体を指定できる場合は MJ、GJ、EX の順に設定できます。
異体字によっては対応する面を直接指定する必要があります。
GJの私用領域は、交換先でも同じ対応表を要します。行政機関による公式フォントではありません。

wght 300〜700、標準は400。Light、Regular、Medium、SemiBold、Boldの5段階を登録しました。
合計125,895グリフで、表示字形125,888、空白4、.notdef 3を含みます。
各面の表示字形数には、同じ文字に対応する異体字や縦書き専用のものも含みます。

{lines}

参考書体からの比較画像とUnicodeのPDF図表は収録していません。
字形ごとの出典と符号位置は sources.tsv、検査の記録は manifest.json にあります。
未符号化の縦用字形には対応元のGIDを記載しています。
書体の出典と著作権表示は NOTICE.txt、再配布に必要な条件は OFL.txt と LICENSES 内を参照してください。

検査範囲
全表示字形の401整数ウェイト、可変版の標準と静的版の一致、輪郭の向き・交差、各面の文字割り当てと縦書きを検査しました。
曲線を近似した交差検査です。端数ウェイトや読みやすさ、文字同定の正しさは保証できません。
標準400を128 pxで描くと、MJ面には同じ基底文字に対し同形になる組が{k}組あります。
細かな太さの変化で墨面積が逆転する例や、太字との差が小さい例の集計を manifest.json に載せました。
"""
    notice = f"""Bunsen {style} Proof. Local modified font collection, version 0.902.
Copyright (c) 2026 moji contributors (https://github.com/sorane-dev/moji).
SIL Open Font License, Version 1.1. See OFL.txt.
No new Reserved Font Name is declared.

Derived from Bunsen {style} Pan-CJK v0.9.0. Recovered outlines and learned wght axis.
https://github.com/sorane-dev/moji/releases/tag/bunsen-v0.9.0
GlyphWiki KAGE data, Copyright 2009 GlyphWiki Project. See LICENSES/GLYPHWIKI-LICENSE.txt.
Unicode character and variation sequence data. See LICENSES/UNICODE-LICENSE-V3.txt.

Additional Administrative Standard Mincho, acgjm-20260818.
Copyright (c) 2026, Digital Agency Government of Japan (https://www.digital.go.jp/),
with Reserved Font Name "GJMincho", "GJ明朝", and "追加文字行政事務標準明朝".
Distributed here in modified form under SIL OFL 1.1. See LICENSES/ACGJM-OFL.txt.
https://www.digital.go.jp/policies/local_governments/character-specification

Noto Serif CJK JP, © 2017-2024 Adobe (http://www.adobe.com/).
SIL OFL 1.1. See LICENSES/NOTO-SERIF-CJK-OFL.txt.
https://github.com/notofonts/noto-cjk
"""
    if gothic:
        notice += """
Noto Sans CJK JP, © 2014-2021 Adobe (http://www.adobe.com/), with Reserved Font Name 'Source'.
SIL OFL 1.1. See LICENSES/NOTO-SANS-CJK-OFL.txt.
Noto Sans was used for the indicated regular glyphs and weight training.
The GJ style models use KAGE and Noto Serif/Sans pairs.
"""
    else:
        notice += """
Noto Serif was used for the indicated EX glyphs and for weight training.
One MJ glyph was rendered directly from https://glyphwiki.org/wiki/jmj-059401 .
"""
    return {"README.txt": explanation.encode(), "NOTICE.txt": notice.encode()}


def ship(root, style, folder, ots, *, reuse=False):
    if reuse:
        evidence = read(folder / "collection.json")
        file = folder / ("Bunsen" + style + "Proof-VF.otc")
        raw = (folder / "sources.tsv").read_bytes()
        guard(
            evidence["collection"] == file.name
            and evidence["style"] == style
            and evidence["sha256"] == digest(file)
            and evidence["mapping"] == digest(folder / "sources.tsv"),
            "stale collection",
        )
        text = io.StringIO()
        text.write("face\tgid\tsequences\tvertical_for_gid\tgj_name\tsource\tkey_or_gid\n")
        for i, g in enumerate(GROUPS):
            plan, info, roles, record = validate_face(root, style, g)
            lookups = verify_tables(source_path(root, style, g), file, i, style, g)
            text.writelines(sources_for_face(root, style, g, plan, info, roles))
            guard(
                record | {"lookup_pairs": 2 * len(lookups)} == evidence["evidence"][g], "incomplete checks"
            )
        guard(text.getvalue().encode() == raw, "different source map")
    else:
        file, evidence, raw = prepare(root, style, folder, ots)
    entries, evidence["materials"] = attest(root, style)
    entries.update(documentation(style, evidence))
    entries.update(
        {
            "manifest.json": (json.dumps(evidence, ensure_ascii=False, indent=2) + "\n").encode(),
            "sources.tsv": raw,
            file.name: file.read_bytes(),
        }
    )
    output = folder / file.with_suffix(".zip").name
    tokens = archive(output, entries)
    guard(tokens[file.name] == evidence["sha256"], "changed OTC")
    summary = dict(
        style=style,
        name=output.name,
        sha256=digest(output),
        collection=evidence["sha256"],
        bytes=output.stat().st_size,
        inputs={g: INPUTS[style, g][0] for g in GROUPS},
        files=tokens,
    )
    store(output.with_suffix(".package.json"), summary)
    print("local proof", output.name, summary["sha256"], summary["bytes"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=JAPANESE)
    p.add_argument("--ots", type=Path, default=Path("ots-sanitize"))
    p.add_argument("--reuse", action="store_true")
    opt = p.parse_args()
    ship(opt.root, opt.style, opt.root / "collections" / opt.style, opt.ots, reuse=opt.reuse)
