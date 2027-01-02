"""Verify serialized inputs, role-specific drawings and line layout without fallback."""

from __future__ import annotations

import csv
import hashlib
from collections import Counter
from statistics import median
from unicodedata import category

import freetype as ft
import numpy as np
import uharfbuzz as hb
from bunsen_gothic.gothic_quality import render, soft_iou
from bunsen_gothic.proof_metrics import variant_pairs
from fontTools.ttLib import TTFont
from noto_parts import check, sha, shape

from .. import audit, figure_checks, figure_panels, geometry, supplements
from ..gj_check import compare_face
from ..repertoire import FACES, aliases, equivalent, fingerprint, mapping, sequence
from ..static import EM, ORIGIN
from .build import BASE_GLYPHS, BASE_HASH, GJ_HASH, MJ_HASH, names
from .regional import EARLIER_FILE, EARLIER_MARK, REGIONS, previous
from .sources import CJK, VOICED, feature, group, parse, rows
from .variants import FITTED

BMP_HASH = "000182df996f25676ef5e2a52adb0c875a789fe01e289927d0dca47a8caa80b1"
EXTENDED_BMP_HASH = "886b8cf295c37c86001105c518575e9c100511d327e3e9aa9238684fd46a3da6"
BLANK = {
    0,
    13,
    0x2000,
    0x2001,
    *range(0x2004, 0x200C),
    0x2028,
    0x2029,
    0x202F,
    0x205F,
    *range(0x2060, 0x2065),
    *range(0x2066, 0x206A),
    0xFE00,
    0xFEFF,
}
INVISIBLE = {
    0x34F,
    *range(0x200B, 0x2010),
    *range(0x202A, 0x202F),
    *range(0x2060, 0x2065),
    *range(0x2066, 0x2070),
    0xFE00,
    0xFEFF,
}
SAME = {0x43D9, 0x43E2, 0x2314D, 0x28119}
DIRECT = {
    "body",
    "linked",
    "jis",
    "mapped",
    "registered",
    "jp90",
    "svs",
    "water",
    "noto-alt",
    *("region-" + region for region in REGIONS),
}


def kanji(cp):
    return 0x3400 <= cp <= 0x9FFF or 0xF900 <= cp <= 0xFAFF or 0x20000 <= cp <= 0x323AF


def check_bmp(keys, *, extended=False):
    """Compare single-code-point MJ inputs with the complete 004 BMP subset."""
    bmp = {k: glyph for k, glyph in keys.items() if len(k) == 1 and k[0] < 0x10000}
    count, digest = (29088, EXTENDED_BMP_HASH) if extended else (25899, BMP_HASH)
    check(len(bmp) == count and fingerprint(bmp) == digest, "Changed MJ BMP inputs")
    return len(bmp)


def jis():
    """JIS X 0213:2004 kanji, including the two early plane-one rows."""
    result = {}
    for plane in (1, 2):
        codes = (
            range(14, 95)
            if plane == 1
            else (1, 3, 4, 5, 8, 12, 13, 14, 15, *range(78, 95))
        )
        for row in codes:
            for col in range(1, 95):
                pair = bytes([row + 160, col + 160])
                raw = pair if plane == 1 else b"\x8f" + pair
                try:
                    text = raw.decode("euc_jis_2004")
                except UnicodeDecodeError:
                    continue
                if len(text) != 1 or not kanji(ord(text)):
                    continue
                if plane == 2:
                    level = 4
                else:
                    try:
                        raw.decode("euc_jp")
                        level = 1 if row <= 47 else 2
                    except UnicodeDecodeError:
                        level = 3
                result[ord(text)] = level
    check(
        Counter(result.values()) == {1: 2965, 2: 3390, 3: 1259, 4: 2436}, "JIS decoding"
    )
    return result


def marks(f, shaper, keys, plan):
    """Catch a one-cell displacement of marks and the two uses of U+00B4 etc."""
    order = f.getGlyphOrder()
    for key in VOICED:
        for direction in ("ltr", "ttb"):
            run = shape(shaper, order, key, direction)
            slot = plan.voiced[key]
            if direction == "ttb":
                slot = plan.vert[slot]
            check(
                len(run) == 1
                and order.index(run[0][0]) == list(plan.glyphs).index(slot),
                f"Wrong kana {sequence(key)}",
            )
    for cp in (0x3099, 0x309A):
        # Neither the base nor these two sequences has a precomposed form.
        key = (0x30C6 if cp == 0x309A else 0x306C, cp)
        for direction, expected in (("ltr", (0, 0)), ("ttb", (EM // 2, EM - ORIGIN))):
            run = shape(shaper, order, key, direction)
            check(
                len(run) == 2 and run[-1] == (keys[cp,], 0, 0, *expected),
                f"Detached mark {sequence(key)}",
            )
    count = shared = 0
    for row in rows("symbols.tsv"):
        inputs = group(row["keys"])
        for (cp,) in inputs:
            if not (0x300 <= cp < 0x370 and category(chr(cp)) == "Mn"):
                continue
            count += 1
            run = shape(shaper, order, (ord("q"), cp), "ltr")
            check(len(run) == 2 and run[-1][1:3] == (0, 0), f"Spacing accent {cp:x}")
            if len(inputs) > 1:
                shared += 1
                normal = int(row["cp"], 16)
                other = shape(shaper, order, (ord("q"), normal), "ltr")
                check(
                    len(other) == 2
                    and other[-1][0] == run[-1][0]
                    and other[-1][1] > 0
                    and other[-1][3:] == (0, 0)
                    and run[-1][3:] != (0, 0),
                    f"Lost spacing alias {normal:x}",
                )
    check((count, shared) == (37, 11), "Unexpected accent repertoire")
    return {"latin_marks": count, "spacing_aliases": shared, "voiced_kana": len(VOICED)}


def original_inputs(f, keys):
    # The eight new default SVS aliases for punctuation point into
    # the old slot range. Existing ideographic SVS stay in the audit.
    core = {
        k: g
        for k, g in keys.items()
        if f.getGlyphID(g) < BASE_GLYPHS and (len(k) == 1 or kanji(k[0]))
    }
    check(fingerprint(core) == BASE_HASH, "Changed original MJ aliases")
    return core


def blanks(f, keys, face):
    if face == "GJ":
        return audit.verify_blanks(f, keys, face)
    core = original_inputs(f, keys)
    extra = {
        k
        for k, n in keys.items()
        if k not in core and not f["glyf"][n].numberOfContours
    }
    check(extra == {(cp,) for cp in BLANK}, "Missing drawing in added repertoire")
    return audit.verify_blanks(f, core, face) + [sequence(k) for k in sorted(extra)]


def extended_layout(f, shaper, keys, pairs):
    visible = {k: n for k, n in keys.items() if len(k) > 1 or k[0] not in INVISIBLE}
    total = audit.layout(f, shaper, visible, pairs)
    if pairs:
        order = f.getGlyphOrder()
        for c in sorted(INVISIBLE):
            for direction in ("ltr", "ttb"):
                run = shape(shaper, order, (c,), direction)
                check(
                    len(run) == 1 and run[0][:3] == (keys[32,], 0, 0),
                    f"Visible format character {c:X}",
                )
    return total


def check_widths(f, shaper, keys):
    """Verify advances after shaping, including shared spacing/combining slots."""
    count = 0
    for tag, text, width in (
        ("fwid", "°′″¨´", EM),
        ("hwid", "¯0123456789", EM // 2),
        ("pwid", "゠", round(0.54 * EM)),
        ("fwid", "\u0301\u0308", 0),
        ("hwid", "\u0304", 0),
    ):
        substitutions = feature(f, tag)
        for c in text:
            buf = hb.Buffer()
            buf.add_str(c)
            buf.guess_segment_properties()
            hb.shape(shaper, buf, {tag: 1})
            check(
                len(buf.glyph_infos) == 1
                and f.getGlyphName(buf.glyph_infos[0].codepoint)
                == substitutions.get(keys[ord(c),])
                and buf.glyph_positions[0].x_advance == width,
                f"Wrong {tag} width U+{ord(c):04X}",
            )
            count += 1
    return count


def layout(f, shaper, keys, pairs, plan, noto):
    total = extended_layout(f, shaper, keys, pairs)
    if not pairs:
        check(not total, "Unexpected GJ substitutions")
        return {}
    check(total == 415, "Vertical repertoire changed")
    check(f["hmtx"][keys[0x361,]][0] == 0, "Spacing tie bar")
    check(all(f["hmtx"][keys[c,]][0] == 2048 for c in range(48, 58)), "Tabular figures")
    jp = feature(f, "jp90")
    for row in rows("jp90.tsv"):
        cp = int(row["cp"], 16)
        key = parse(row["target"])
        buf = hb.Buffer()
        buf.add_codepoints([cp])
        buf.guess_segment_properties()
        buf.language = "ja"
        hb.shape(shaper, buf, {"jp90": 1})
        check(
            len(buf.glyph_infos) == 1
            and f.getGlyphName(buf.glyph_infos[0].codepoint)
            == jp[keys[cp,]]
            == keys[key],
            f"Wrong jp90 substitution U+{cp:04X}",
        )
    check(len(jp) == 160, "Missing jp90 feature")
    # One JIS default requires the Japanese variant with both terminals
    # to preserve the 004 association with MJ012921. The plain Noto
    # default remains accessible on MJ012918.
    expected = dict(noto.getBestCmap())
    expected[0x651D] = "cid62263"
    # A short stroke on the left of 乂, 刄, 夊 or 廴 belongs to MJ006372,
    # MJ007452, MJ009413 or MJ011098. The defaults MJ006373, MJ007453,
    # MJ009414 and MJ011099 omit it.
    for cp, jp_cid, sc_cid in (
        (0x4E42, "cid09600", "cid09601"),
        (0x5204, "cid11144", "cid11145"),
        (0x590A, "cid14000", "cid14001"),
        (0x5EF4, "cid17137", "cid17138"),
    ):
        expected[cp] = sc_cid
        check(
            plan.origins[plan.keys[cp, 0xE0101]] == ("region-JP", jp_cid)
            and plan.origins[plan.keys[cp,]] == ("region-SC", sc_cid)
            and plan.keys[cp,] == plan.keys[cp, 0xE0102],
            f"Wrong {chr(cp)} variants",
        )
    # JB1908 (E0105) has the longer ice radical. MJ007414 (E0107)
    # has the low dot beneath it and takes the plain Japanese donor.
    expected[0x51DE] = "cid62032"
    check(
        plan.keys[0x51DE,] == plan.keys[0x51DE, 0xE0105]
        and plan.origins[plan.keys[0x51DE, 0xE0107]] == ("region-JP", "cid11087"),
        "Wrong 凞 variants",
    )
    # The plain Japanese 斵 has a horizontal foot (MJ013094).
    # MJ013093 takes its rising foot from the Japanese 斲.
    cp = 0x65B5
    check(
        plan.keys[cp,] == plan.keys[cp, 0xE0102]
        and plan.origins[plan.keys[cp, 0xE0101]] == ("region-JP", "cid20096")
        and plan.origins[plan.keys[cp,]]
        == ("detail", "cid20096 / 下の横画を右上がりに、斲 cid20089"),
        "Wrong 斵 variants",
    )
    levels = jis()
    # U+7F90, MJ020597. The two horizontal branches in the crown
    # are separate. There is no separate JIS donor for this form.
    check(
        plan.origins[plan.keys[0x7F90,]]
        == ("detail", "羐 cid31877 / 冠を左右の縦画の内側で止める"),
        "Wrong 羐 crown",
    )
    # All ten forms retain their Japanese base and a closed right-hand
    # 瓦. Three use a level foot, including the default 甑. Its jp90
    # counterpart has a different left side and a curved foot.
    tiles = set(map(ord, "瓯瓶瓺瓿甁甄甌甎甑砙"))
    check(tiles <= levels.keys(), "JIS tile list changed")
    for cp in tiles:
        ch = chr(cp)
        donors = ch + " " + expected[cp]
        if ch in "瓶甁":
            donors += "、甑 cid26899"
        elif ch == "砙":
            donors += "、瓶 cid26833"
        end = "水平に折って" if ch in "瓶甁甑" else "斜めに曲げて"
        description = f"{donors} / 瓦の左下の画は右脚につなげ、右脚を{end}はねる"
        check(
            plan.origins[plan.keys[cp,]] == ("detail", description),
            f"Unexpected Noto tile donor for {ch}",
        )
    # U+9172 MJ026478 keeps JP cid41044 except for the two bar lengths.
    # The variant with a horizontal head on the right has its own source.
    check(
        plan.keys[0x9172,] == plan.keys[0x9172, 0xE0102]
        and plan.origins[plan.keys[0x9172,]]
        == ("detail", "酲 cid41044 / 呈の下は壬。中の横画は短く、下の横画は長くする")
        and plan.origins[plan.keys[0x9172, 0xE0103]] == ("region-SC", "cid41045"),
        "Wrong 酲 variants",
    )
    # A hook on the left of 廴 is a different MJ figure even in the JIS set.
    # Retain the Japanese base, and pin every secondary component here too.
    steps = set(map(ord, "娗犍筳莚蜑鋌頲𢌞𦧝莛𦿸霆埏挻旔梴涎"))
    check(steps <= levels.keys(), "JIS step list changed")
    for cp in steps:
        requirement = "廴の交差の左上には短い払いを付けない"
        donors = chr(cp) + " " + expected[cp]
        if chr(cp) == "莛":
            donors += "、筳 cid29817"
            requirement = "草冠の横画をつなぐ。壬は中の横画が長い。" + requirement
        elif chr(cp) == "𦿸":
            donors = "蜑 cid36029、" + donors
            requirement = "草冠をつなぐ。延の中の縦画を下端で右に曲げる。" + requirement
        elif chr(cp) == "霆":
            donors += "、莛 cid34075、筳 cid29817"
            requirement = (
                "雨冠の内側は横画が四本。廴は短い払いなし。壬は中の横画を長くする"
            )
        check(
            plan.origins[plan.keys[cp,]] == ("detail", donors + " / " + requirement),
            f"Unexpected 廴 for {chr(cp)}",
        )
    peaks = {ord("攜"), ord("觿")}
    check(peaks <= levels.keys(), "JIS 巂 list changed")
    for cp in peaks:
        donors = chr(cp) + " " + expected[cp] + "、冏 cid10961"
        if chr(cp) == "觿":
            donors += "、攜 cid19848"
        check(
            plan.origins[plan.keys[cp,]]
            == ("detail", donors + " / 巂の隹を左払いに、冏の右を縦から横に折る"),
            f"Unexpected 巂 for {chr(cp)}",
        )
    # The MJ default has two bars and a full-length right stem.
    check(
        0x9F9C in levels
        and expected[0x9F9C] == "cid47400"
        and plan.origins[plan.keys[0x9F9C,]]
        == (
            "detail",
            "龜 cid47400 / 角頭、中央を二本の横画で貫き、右の縦画を底まで通す",
        ),
        "Unexpected default 龜",
    )
    # Keep both JIS donors and jp90 蠅. The gap is between the short
    # diagonal and the stem on 繩 and 蠅, while 鼂 has a level bar.
    frogs = {0x7E69, 0x9F02, 0x9F03, 0x9F08}
    check(
        plan.keys[0x9F08,] == plan.keys[0x9F08, 0xE0103]
        and plan.origins[plan.keys[0x9F08,]]
        == ("detail", "鼈 cid47065 / 上の点と冂の中の払いを離す"),
        "Wrong 鼈 default",
    )
    check(
        plan.keys[0x9F03,] == plan.keys[0x9F03, 0xE0102]
        and plan.origins[plan.keys[0x9F03,]] == ("region-SC", "cid47055")
        and plan.origins[plan.keys[0x9F03, 0xE0101]] == ("region-JP", "cid47054"),
        "Wrong 鼃 variants",
    )
    check(frogs <= levels.keys(), "JIS 黽 set changed")
    for cp, n, cid in (
        (0x7E69, 1, "cid31431"),
        (0x9F02, 2, "cid47051"),
        (0x8805, 3, "cid61933"),
    ):
        key = plan.keys[cp, 0xE0100 + n]
        if cp in frogs:
            check(
                key == plan.keys[cp,] and cid == expected[cp],
                f"Wrong default {chr(cp)}",
            )
        desc = (
            "黽の左上を横画にして中央の縦画につなぐ"
            if cp == 0x9F02
            else "黽の左上の払いを中央の縦画から離す"
        )
        check(
            plan.origins[key] == ("detail", f"{chr(cp)} {cid} / {desc}"),
            f"Unexpected 黽 in {chr(cp)}",
        )
    # MJ028047 keeps the Japanese 韆. Its diagonal meets the upper frame,
    # and the terminal at the left of that diagonal is detached from 辶.
    key = plan.keys[0x97C6,]
    check(
        0x97C6 in levels
        and key == plan.keys[0x97C6, 0xE0101]
        and plan.origins[key]
        == ("detail", "韆 cid43732 / 二点のしんにょう。中央の左払いを覀につなぐ"),
        "Unexpected JIS 韆",
    )
    # Keep 倂 with MJ006815 at the default input, and the flat stroke at MJ006816.
    key = plan.keys[0x5002,]
    check(
        0x5002 in levels
        and key == plan.keys[0x5002, 0xE0102]
        and plan.origins[key]
        == (
            "detail",
            "倂 cid10255、幷 cid16884 / 人偏の右は幷。上の横画をつなぎ、左の中の横画を右上がりにする",
        ),
        "Unexpected JIS 倂",
    )
    # MJ016574 uses the original Japanese fire radical. Both pairs of
    # sweeps are retained, with straight verticals ending above 白.
    check(
        0x71A0 in levels
        and expected[0x71A0] == "cid25324"
        and plan.origins[plan.keys[0x71A0,]]
        == (
            "detail",
            "熠 cid25324、翟 cid32035、習 cid62559 / 火偏。羽の左右に左払いを二本ずつ置き、縦画は下ではねない",
        ),
        "Unexpected JIS 熠",
    )
    # Both Japanese defaults retain their donors. Close the narrow gap above 韭.
    for cp, cid, prefix in (
        (0x97F1, "cid43822", ""),
        (0x7C64, "cid30334", "竹冠の下の"),
    ):
        check(
            cp in levels
            and expected[cp] == cid
            and plan.origins[plan.keys[cp,]]
            == (
                "detail",
                f"{chr(cp)} {cid} / {prefix}韭の二本の縦画を戈の横画につなぐ",
            ),
            f"Unexpected JIS {chr(cp)}",
        )
    check(
        plan.keys[0x97F1,] == plan.keys[0x97F1, 0xE0101]
        and plan.keys[0x97F1,] != plan.keys[0x97F1, 0xE0102],
        "Distinct 韱 sequences",
    )
    # On these eight defaults the same Japanese donor is used with
    # the two posts joined to 日 or 田. Keep 異, 冀 and 戴 on their
    # original MJ sequences. The alternate 翼 forms are not defaults.
    posts = set(map(ord, "冀戴暴曝瀑爆異糞"))
    check(posts <= levels.keys(), "JIS 共 list changed")
    for cp in posts:
        key = plan.keys[cp,]
        check(
            plan.origins[key]
            == ("detail", expected[cp] + " / 共の縦画を上の横画につなぐ"),
            f"Unexpected 共 donor for {chr(cp)}",
        )
        if chr(cp) in "冀戴異":
            check(
                key == plan.keys[cp, 0xE0101] and key != plan.keys[cp, 0xE0102],
                f"Unexpected default 共 variant for {chr(cp)}",
            )
    for cp in (
        levels.keys()
        - {0x65B5, 0x7F90, 0x9172, 0x9F9C, 0x97C6, 0x5002, 0x71A0, 0x97F1, 0x7C64}
        - tiles
        - steps
        - peaks
        - frogs
        - posts
    ):
        method, src = plan.origins[plan.keys[cp,]]
        check(
            method in DIRECT and src == expected[cp],
            f"Unexpected Noto donor for {chr(cp)}",
        )
    return {
        **marks(f, shaper, keys, plan),
        "width_tests": check_widths(f, shaper, keys),
        "kanji_by_level": dict(sorted(Counter(levels.values()).items())),
        "jp90": len(jp),
        "combining": len(pairs) + len(VOICED),
        "combining_pup": len(pairs),
        "vert": total,
    }


def variant_check(f, face):
    pairs = variant_pairs(f)
    names = aliases(mapping(f))
    identical = []
    for i, j in pairs:
        if not np.array_equal(
            render(face, i, 256, pad=64), render(face, j, 256, pad=64)
        ):
            continue
        group = [names[f.getGlyphName(g)] for g in (i, j)]
        bases = {cp for keys in group for cp, *rest in keys if rest}
        check(len(bases) == 1 and bases <= SAME, f"New identical variants {i}/{j}")
        identical.append([list(map(sequence, keys)) for keys in group])
    check(len(identical) == len(SAME), "Unreviewed coincident designs")
    check(len(pairs) == 8275, "Variation groups changed")
    return {"pairs": len(pairs), "identical_at_256px": identical}


def raster(plan, face, noto, folder, out):
    """Check at a common baseline. Undo documented optical offsets for donor IoU."""
    reference = ft.Face(str(folder / CJK))
    historical = ft.Face(str(folder / EARLIER_FILE))
    with previous(folder) as legacy:
        old_ids = legacy.getReverseGlyphMap()
    groups = aliases(plan.keys)
    scores = []
    matches = {}
    duplicates = Counter()
    matrix = ft.Matrix(65536, 0, 0, 65536)
    with (out / "homographs.tsv").open("w", encoding="utf8", newline="") as fp:
        log = csv.writer(fp, delimiter="\t", lineterminator="\n")
        log.writerow(["method", "first", "second"])
        for gid, name in enumerate(plan.glyphs):
            if name not in groups:
                continue
            kind, label = plan.origins[name]
            bitmap = render(face, gid, 144, pad=36, baseline=127)
            if not bitmap.any():
                if kind not in ("hint", "space") and not all(
                    k[0] in BLANK for k in groups[name]
                ):
                    # Several zero-width accents sit entirely outside the
                    # normal crop. Verify the unclipped FreeType bitmap.
                    face.load_glyph(gid, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING)
                    check(any(face.glyph.bitmap.buffer), f"Blank drawing {gid}")
                continue
            other = matches.setdefault(hashlib.sha256(bitmap).digest(), name)
            if other != name:
                check(
                    (
                        plan.origins[other][0] == kind
                        and kind in ("latin", "cjk", "manual")
                    )
                    or kind in ("extra-latin", "extra-cjk"),
                    f"Unreviewed duplicate {name}/{other}",
                )
                duplicates[kind] += 1
                log.writerow(
                    [
                        kind,
                        *[" | ".join(map(sequence, groups[n])) for n in (name, other)],
                    ]
                )
            if (
                kind not in DIRECT
                or not label.startswith("cid")
                or label.partition(" / ")[0] in FITTED
            ):
                continue
            if name in plan.shifts:
                dx, dy = plan.shifts[name]
                face.set_transform(
                    matrix, ft.Vector(round(-dx * 144 / 64), round(-dy * 144 / 64))
                )
                try:
                    bitmap = render(face, gid, 144, pad=36, baseline=127)
                finally:
                    face.set_transform(matrix, ft.Vector(0, 0))
            if label.endswith(EARLIER_MARK):
                ref = render(
                    historical,
                    old_ids[label.removesuffix(EARLIER_MARK)],
                    144,
                    pad=36,
                    baseline=127,
                )
            else:
                ref = render(
                    reference, noto.getGlyphID(label), 144, pad=36, baseline=127
                )
            scores.append(soft_iou(bitmap, ref))
    check(min(scores) > 0.985, "Unexpected change to the CJK donor")
    return {
        "size": 144,
        "aligned_drawings": len(scores),
        "min_iou": round(min(scores), 6),
        "median_iou": round(median(scores), 6),
        "optical_offsets": len(plan.shifts),
        "repeated_drawings": dict(duplicates),
    }


def figure_check(font, face):
    """Run the transferable shape checks again on the actual Regular.

    MJ numbering for this build has been bound to the frozen sequence map,
    including selectors. No reference font is needed to repeat these checks.
    """
    inputs = mapping(font)
    count = features = panels = 0
    failures = []
    for item in figure_checks.forms().values():
        check(item.codes in inputs, f"Missing proof input {item.figure}")
        if not item.probe:
            continue
        count += 1
        gid = font.getGlyphID(inputs[item.codes])
        bitmap = render(face, gid, 160, pad=4, baseline=145)
        observed, status = figure_checks.measure(item, bitmap)
        if status != "match":
            failures.append((item.figure, item.probe, observed, status))
        for name in figure_checks.probes(item.probe):
            features += 1
            if name in figure_panels.PANELS:
                panels += 1
                if figure_panels.measure(bitmap, name, spacing=True) is None:
                    failures.append((item.figure, name, "spacing"))
    check(not failures, f"Regular proof failures {failures[:12]}")
    return {
        "figures": count,
        "features": features,
        "spacing": panels,
        "sha256": sha(figure_checks.TABLE),
    }


def validate(path, plans, pairs, noto, folder):
    data = path.read_bytes()
    faces = {}
    combined = set()
    report = {
        "filename": path.name,
        "bytes": len(data),
        "sha256": sha(path),
        "faces": faces,
    }
    for i, plan in enumerate(plans):
        tag = FACES[i]
        print(path.name, tag, "checking serialized font", flush=True)
        with TTFont(path, fontNumber=i, lazy=True, checkChecksums=2) as f:
            for table in f.reader.tables:
                f.reader[table]
            check(
                "fvar" not in f and "gvar" not in f and f["OS/2"].usWeightClass == 400,
                "Expected static Regular",
            )
            check(
                f["name"].getDebugName(6) == names(i)[6],
                "Wrong PostScript name",
            )
            keys = mapping(f)
            equivalent(plan.keys, keys)
            order = list(plan.glyphs)
            check(
                all(order[f.getGlyphID(n)] == plan.keys[k] for k, n in keys.items()),
                "GID order differs from ledger",
            )
            sig = fingerprint(keys)
            expected = GJ_HASH if i else MJ_HASH
            check(sig == expected, f"Changed {tag} repertoire")
            shaper = hb.Font(hb.Face(data, i))
            check(
                len(order) == f["maxp"].numGlyphs == shaper.face.glyph_count,
                "Glyph count",
            )
            combined.update(keys)
            n = len(f.getBestCmap())
            faces[tag] = {
                "scalars": n,
                "variations": len(keys) - n,
                "encoded_glyphs": len(set(keys.values())),
                "glyphs": len(order),
                "intentionally_blank": blanks(f, keys, tag),
                "alias_sha256": sig,
                "nonempty_outlines_checked": geometry.check_saved(f),
                "layout": layout(f, shaper, keys, {} if i else pairs, plan, noto),
            }
            if i:
                continue
            faces[tag]["bmp_scalars"] = check_bmp(keys, extended=True)
            face = ft.Face(str(path))
            check(
                face.num_faces == 2 and face.num_glyphs == len(order),
                "Wrong collection",
            )
            report["raster"] = raster(plan, face, noto, folder, path.parent / "DATA")
            report["variants"] = variant_check(f, face)
            report["proof"] = figure_check(f, face)
    report["distinct_scalars"] = sum(len(k) == 1 for k in combined)
    report["special"] = supplements.audit(path, folder, "Serif")
    report["administrative"] = compare_face(
        folder, path, "Serif", path.parent / "DATA/Serif-GJ.tsv"
    )
    check(not report["administrative"]["either_warning"], "New GJ warning")
    return report
