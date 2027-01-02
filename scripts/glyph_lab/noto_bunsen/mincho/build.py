"""Build the two static Regular faces and serialize their provenance."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from compact_collection import combine
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import newTable
from noto_parts import check

from ..repertoire import FACES, aliases, sequence
from ..static import EM, ORIGIN
from . import VERSION, layout
from .sources import HERE, parse, verify_sources

FAMILY = "Bunsen Mincho OFL"
PACKAGE = f"BunsenMinchoOFL-v{VERSION}"
FONT = "BunsenMinchoOFL-Regular.otc"
BASE_HASH = "5312f35735ac1be5e9bee57b1b2549e9045af498c040d6ab32a2b8597b7f1516"
MJ_HASH = "c2a2b8e8d2afb79e328494f6fae72f34f6b180b237d5e75a5425175097c88697"
BASE_GLYPHS = 61368
GJ_HASH = "f7cfa67e015fbaac23a762d92afe51dcb5126fac4132e3d48fb7c29006037699"
# Fixed OpenType timestamp, independent of the build machine and its local time.
EPOCH = 3881520000
PROJECT = "Copyright (c) 2026 moji contributors (https://github.com/sorane-dev/moji)."
CJK = "© 2017-2024 Adobe (http://www.adobe.com/)."
WEST = "Copyright 2015 Google LLC. All Rights Reserved."
HENTAIGANA = (
    "Copyright 2023 The Noto Project Authors (https://github.com/notofonts/hentaigana)"
)
ADMIN = 'Copyright (c) 2026, Digital Agency Government of Japan (https://www.digital.go.jp/), with Reserved Font Name "GJMincho", "GJ明朝", and "追加文字行政事務標準明朝".'


def names(index, *, compatible=False):
    jp = "文選明朝 OFL" + (" GJ面" if index else "")
    name = FAMILY + (" GJ Face" if index else "")
    if compatible:
        check(index == 0, "Only MJ has a compatible face")
        name += " MJ Compat"
        jp += " MJ互換"
    ps = name.replace(" ", "") + "-Regular"
    credits = [PROJECT, CJK]
    if index:
        credits.append(ADMIN)
    else:
        credits.extend(
            [
                "Copyright © 2017 Adobe Systems Incorporated (http://www.adobe.com/).",
                WEST,
                HENTAIGANA,
            ]
        )
    return {
        0: " ".join(credits),
        1: {"en": name, "ja": jp},
        2: "Regular",
        3: f"{VERSION};MOJI;{ps}",
        4: {"en": name + " Regular", "ja": jp + " Regular"},
        5: "Version " + VERSION,
        6: ps,
        8: "moji contributors",
        10: "Static Regular. See NOTICE.txt and OFL.txt.",
        11: "https://github.com/sorane-dev/moji",
        13: "This Font Software is licensed under the SIL Open Font License, Version 1.1.",
        14: "https://openfontlicense.org/",
    }


def ordered_slots(keys, vertical, tokens):
    """Resolve the frozen 004 slot order using Unicode representatives only.

    All aliases of a glyph share one slot. A v: token points to the
    vertical alternate of its representative character. No old font,
    metrics or outlines are needed, even for unencoded glyphs.
    """
    slots = [".notdef"]
    for token in tokens:
        vert = token.startswith("v:")
        key = parse(token.removeprefix("v:"))
        check(key in keys, f"Unassigned order entry {token}")
        name = keys[key]
        if vert:
            check(name in vertical, f"Missing vertical entry {token}")
            name = vertical[name]
        slots.append(name)
    check(len(slots) == len(set(slots)), "Duplicate entry in glyph order")
    return slots


def order_mj(mj):
    tokens = (HERE / "order.txt").read_text(encoding="ascii").split()
    order = ordered_slots(mj.keys, mj.vert, tokens)
    assigned = set(order)
    check(len(assigned) == 61186, "004 MJ GID mismatch")
    extra = [n for n in mj.glyphs if n not in assigned]
    check(
        len(extra) == 182 and all(mj.origins[n][0] in ("vert", "kana") for n in extra),
        "Unexpected additional drawing",
    )
    order.extend(extra)
    check(len(order) == len(mj.glyphs), "Incomplete MJ glyph order")
    mj.glyphs = {n: mj.glyphs[n] for n in order}


def member(plan, index, pairs, noto, latin):
    verify_sources(plan.origins.values(), FACES[index])
    check(
        plan.glyphs.keys() == plan.origins.keys() and all(plan.glyphs.values()),
        "Unassigned glyph",
    )
    check(len(plan.glyphs) < 65536, "Exceeded OpenType GID capacity")
    fb = FontBuilder(EM, isTTF=True)
    fb.font.recalcTimestamp = False
    fb.setupGlyphOrder(list(plan.glyphs))
    main = {k[0]: n for k, n in plan.keys.items() if len(k) == 1}
    variants = [(*k, n) for k, n in sorted(plan.keys.items()) if len(k) == 2]
    check(all(c in main for c, v, n in variants), "Missing IVS base")
    fb.setupCharacterMap(main, uvs=variants or None)
    fb.setupGlyf(plan.glyphs)
    fb.setupHorizontalMetrics(plan.horizontal)
    fb.setupHorizontalHeader(ascent=ORIGIN, descent=ORIGIN - EM, lineGap=0)
    fb.setupVerticalMetrics(plan.vertical)
    fb.setupVerticalHeader(ascent=EM // 2, descent=-EM // 2, lineGap=0)
    top = max(ORIGIN, max(g.yMax for g in plan.glyphs.values()))
    bottom = max(EM - ORIGIN, -min(g.yMin for g in plan.glyphs.values()))
    fb.setupNameTable(names(index), mac=False)
    fb.setupOS2(
        version=4,
        usWeightClass=400,
        usWidthClass=5,
        fsType=0,
        fsSelection=0xC0,
        sTypoAscender=ORIGIN,
        sTypoDescender=ORIGIN - EM,
        sTypoLineGap=0,
        usWinAscent=top,
        usWinDescent=bottom,
        sxHeight=2195,
        sCapHeight=2925,
        usMaxContext=1 if index else 6,
        achVendID="MOJI",
    )
    fb.setupPost(keepGlyphNames=False)
    # Prefer antialiasing without grid fitting on these unhinted outlines.
    fb.font["gasp"] = newTable("gasp")
    fb.font["gasp"].gaspRange = {0xFFFF: 0x000A}
    fb.font["head"].created = fb.font["head"].modified = EPOCH
    fb.font["head"].fontRevision = float(VERSION)
    features = {} if index else layout.apply(fb.font, plan, pairs, noto, latin)
    return fb.font, features


def write(out, plans, pairs, noto, latin, sequences):
    from . import compat

    counts = {}
    path = out / FONT
    folder = out / "DATA"
    folder.mkdir(exist_ok=True, parents=True)
    with (
        (folder / "Serif.tsv").open("w", encoding="utf8", newline="") as fp,
        (folder / "unencoded.tsv").open("w", encoding="utf8", newline="") as aux,
        TemporaryDirectory(dir=out) as tmp,
    ):
        ledger = csv.writer(fp, delimiter="\t", lineterminator="\n")
        extra = csv.writer(aux, delimiter="\t", lineterminator="\n")
        ledger.writerow(["face", "gid", "keys", "method", "source"])
        extra.writerow(["face", "gid", "purpose", "method", "source"])
        files = []
        for i, plan in enumerate(plans):
            tag = FACES[i]
            font, rules = member(plan, i, pairs, noto, latin)
            if i == 0:
                features = rules
            groups = aliases(plan.keys)
            combined = {n: key for key, n in plan.voiced.items()}
            unencoded = {
                v: "vert " + sequence(combined[n] if n in combined else groups[n][0])
                for n, v in plan.vert.items()
                if v not in groups
            }
            unencoded.update({n: "ccmp " + sequence(k) for n, k in combined.items()})
            unencoded.update(plan.purposes)
            unencoded[".notdef"] = ".notdef"
            stats = Counter()
            for gid, n in enumerate(font.getGlyphOrder()):
                method, src = plan.origins[n]
                if n in plan.shifts:
                    dx, dy = plan.shifts[n]
                    src += f" / shift({dx},{dy})"
                if n in groups:
                    ledger.writerow(
                        [tag, gid, " | ".join(map(sequence, groups[n])), method, src]
                    )
                    stats[method] += 1
                else:
                    extra.writerow([tag, gid, unencoded[n], method, src])
            counts[tag] = dict(stats)
            file = Path(tmp) / (tag + ".ttf")
            font.save(file)
            files.append(file)
            if i == 0:
                compat.write(font, plan, sequences, out / compat.FONT)
        combine(files, path)
    print(FONT, "saved", counts, flush=True)
    return path, counts, features
