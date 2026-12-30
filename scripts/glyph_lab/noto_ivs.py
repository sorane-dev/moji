"""Candidate Moji_Joho to Adobe-Japan1 IVS correspondences, separate from font building.

An identical alias target is a lead for inspection, not evidence that the
outlines are interchangeable. No GlyphWiki geometry is drawn or transferred.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import freetype as ft
import numpy as np
import uharfbuzz as hb

from bunsen_gothic.gothic_quality import render
from noto_parts import HASHES, check, original, sha, shape, signature, unicode_map
from pan_registry import DUMP_SHA, IVD_SHA, follow, links


def registered(path):
    check(sha(path) == IVD_SHA, "Expected IVD 2026-08-03")
    mj, aj = {}, {}
    for line in path.read_text(encoding="utf8").splitlines():
        text = line.partition("#")[0].strip()
        if not text:
            continue
        seq, registry, label = [s.strip() for s in text.split(";")]
        cp, vs = (int(t, 16) for t in seq.split())
        if registry == "Moji_Joho":
            mj[cp, vs] = "jmj-" + label.removeprefix("MJ")
        if registry == "Adobe-Japan1":
            aj[cp, vs] = f"aj1-{int(label.removeprefix('CID+')):05d}"
    check(len(mj) == 11392 and len(aj) == 14684, "Unexpected registry")
    return mj, aj


def key(pair):
    return "-".join(f"u{u:04x}" for u in pair)


def index(mapping, definitions):
    result = defaultdict(list)
    for pair, ident in mapping.items():
        a, end = follow(definitions, ident)
        b, other = follow(definitions, key(pair))
        if end and other and a[-1] == b[-1]:
            result[pair[0], a[-1]].append(pair)
    return result


def match(mj, aj, definitions, font_map):
    m = index(mj, definitions)
    a = index(aj, definitions)
    candidates = {}
    for k, seqs in m.items():
        if len(seqs) != 1 or len(a.get(k, ())) != 1:
            continue
        pair, alternate = seqs[0], a[k][0]
        if alternate in font_map and pair not in font_map:
            candidates[pair] = (alternate, k[1], font_map[alternate])
    used = Counter(cid for alt, name, cid in candidates.values())
    return {pair: v for pair, v in candidates.items() if used[v[2]] == 1}


def assess(fonts, style, f, found, mj):
    """Compare each possible pair within the same base. Glyph numbers alone can differ."""
    path = fonts / f"Noto{style}CJK-Regular.ttc"
    renderer = ft.Face(str(path), index=0)
    shaper = hb.Font(hb.Face(path.read_bytes(), 0))
    order = f.getGlyphOrder()
    groups = defaultdict(list)
    for pair, (seq, _, cid) in sorted(found.items()):
        for direction in ("ltr", "ttb"):
            run = shape(shaper, order, seq, direction)
            check(len(run) == 1 and run[0][0] == cid, "Unexpected Japanese shaping")
        groups[pair[0]].append(pair)
    inspected = 0
    warnings = []
    counts = Counter()
    for cp, seqs in groups.items():
        if len(seqs) < 2:
            continue
        gids = {s: f.getGlyphID(found[s][2]) for s in seqs}
        outlines = {s: signature(renderer, gid) for s, gid in gids.items()}
        rasters = {
            s: {
                px: render(renderer, gid, px, pad=px // 4, baseline=round(0.88 * px))
                for px in (16, 32, 256)
            }
            for s, gid in gids.items()
        }
        for a, b in combinations(seqs, 2):
            inspected += 1
            equally = []
            if outlines[a] == outlines[b]:
                equally.append("outline")
            for px, left in rasters[a].items():
                right = rasters[b][px]
                if np.array_equal(left, right):
                    equally.append(f"gray{px}")
                if np.array_equal(left >= 128, right >= 128):
                    equally.append(f"binary{px}")
            if equally:
                counts.update(equally)
                warnings.append(
                    (
                        style,
                        chr(cp),
                        "MJ" + mj[a][4:],
                        "MJ" + mj[b][4:],
                        ",".join(equally),
                    )
                )
    return {"tested_sibling_pairs": inspected, "ties": dict(counts)}, warnings


def specimen(fonts, found, mj, out):
    """Render the Noto source glyphs reached by the existing Adobe sequences."""
    from PIL import Image, ImageDraw, ImageFont

    page = Image.new("RGB", (1312, 940), "#f6f5f1")
    draw = ImageDraw.Draw(page)
    ink = "#182b30"
    green = "#126a61"
    quiet = "#496266"

    def label(x, y, str_, size=21, color=ink, anchor="ls"):
        font = ImageFont.truetype(fonts / "NotoSansCJK-Regular.ttc", size)
        draw.text((x, y), str_, font=font, fill=color, anchor=anchor)

    label(46, 54, "BUNSEN   /   STUDY     02", 20, green)
    label(1266, 54, "Noto CJK JP    •    Regular 400", 20, green, "rs")
    label(44, 117, "異体字の対応候補を見比べる", 42)
    label(
        46,
        162,
        "下の番号は Moji_Joho の候補。字形は Adobe-Japan1 の異体字列で表示したNotoの原字です。",
        21,
        quiet,
    )
    draw.line((46, 194, 1266, 194), ink, 2)
    faces = {
        style: ft.Face(str(fonts / f"Noto{style}CJK-Regular.ttc"), index=0)
        for style in HASHES
    }
    ids = {}
    for style in HASHES:
        with original(fonts, style) as f:
            ids[style] = {
                pair: f.getGlyphID(record[2]) for pair, record in found[style].items()
            }
    for k, c in enumerate("辻湮丈叉"):
        a = [pair for pair in sorted(found["Sans"]) if pair[0] == ord(c)]
        check(len(a) == 2, "Sample missing")
        x = 214 + 267 * k
        label(x + 125, 238, f"U+{ord(c):04X}", 21, green, "ms")
        draw.rounded_rectangle((x, 260, x + 249, 714), 6, fill="white")
        for j, pair in enumerate(a):
            x0 = x + 63 + 124 * j
            label(x0, 699, "MJ" + mj[pair][4:], 17, quiet, "ms")
            label(x0, 670, f"U+{pair[1]:X}", 18, ink, "ms")
            for row, style in enumerate(HASHES):
                mask = render(faces[style], ids[style][pair], 108, baseline=95)
                page.paste(
                    ink,
                    (x0 - 54, 294 + row * 184, x0 + 54, 402 + row * 184),
                    Image.fromarray(mask),
                )
                label(
                    x0,
                    435 + row * 184,
                    f"U+{found[style][pair][0][1]:X}",
                    17,
                    quiet,
                    "ms",
                )
    for row, name in enumerate(("ゴシック", "明朝")):
        label(46, 359 + row * 184, name, 26)
        label(46, 435 + row * 184, "Adobe-Japan1", 17, quiet)
    label(46, 672, "Moji_Joho", 20, green)
    label(46, 700, "照合候補", 17, quiet)
    label(
        46,
        789,
        "「丈」と「叉」は、ゴシックで別のグリフ番号が付いていても、256 px の濃淡画像が一致します。",
        22,
    )
    label(
        46,
        831,
        "明朝では二つの字形が異なります。対応する書体ごとに、識別したい画を確認する必要があります。",
        22,
    )
    draw.line((46, 867, 1266, 867), "#ced9d5", 1)
    label(46, 911, "Unicode IVD  2026-08-03     /     GlyphWiki  2026-12-14", 17, quiet)
    label(1266, 911, "照合用。試作フォントへの追加はありません。", 17, quiet, "rs")
    page.save(out / "variants.png")


def audit(fonts, ivd, dump, out):
    mj, aj = registered(ivd)
    check(sha(dump) == DUMP_SHA, "Expected the 2026-12-14 GlyphWiki dump")
    names = (
        set(mj.values()) | set(aj.values()) | {key(s) for s in mj.keys() | aj.keys()}
    )
    definitions = links(dump, names)
    reports = {}
    warnings = []
    tables = {}
    for style in HASHES:
        with original(fonts, style) as f:
            mapped = unicode_map(f)
            found = match(mj, aj, definitions, mapped)
            check(
                all(
                    mapped[src] == cid and f.getGlyphID(cid) > 0
                    for src, _, cid in found.values()
                ),
                "Mapping",
            )
            tables[style] = found
            summary, disagreements = assess(fonts, style, f, found, mj)
            warnings.extend(disagreements)
            reports[style] = {
                "sha256": HASHES[style],
                **summary,
                "ideographic_sequences": sum(1 for cp, vs in mapped if vs >= 0xE0100),
                "Adobe-Japan1": len(aj.keys() & mapped.keys()),
                "Moji_Joho": len(mj.keys() & mapped.keys()),
                "Moji_Joho_total": len(mj),
                "Moji_Joho_distinct_bases": len({cp for cp, vs in mj}),
                "encoded_bases": len({cp for cp, vs in mj if cp in f.getBestCmap()}),
                "proposals": len(found),
                "bases_with_proposals": len({cp for cp, vs in found}),
                "unresolved": len(mj) - len(found) - len(mj.keys() & mapped.keys()),
            }
    candidates = tables["Sans"]
    check(
        {pair: v[:2] for pair, v in candidates.items()}
        == {pair: v[:2] for pair, v in tables["Serif"].items()},
        "Style mismatch",
    )
    out.mkdir(parents=True, exist_ok=False)
    with (out / "candidates.tsv").open("w", encoding="utf8", newline="") as fp:
        w = csv.writer(fp, delimiter="\t", lineterminator="\n")
        w.writerow(
            (
                "base",
                "Moji_Joho",
                "MJ",
                "Adobe-Japan1",
                "AJ1",
                "alias",
                "Sans_CID",
                "Serif_CID",
            )
        )
        for pair in sorted(candidates):
            cp, vs = pair
            alt, alias, cid = candidates[pair]
            check(cp == alt[0], "Cross-base match")
            w.writerow(
                (
                    chr(cp),
                    f"U+{cp:04X} U+{vs:X}",
                    "MJ" + mj[pair][4:],
                    f"U+{cp:04X} U+{alt[1]:X}",
                    aj[alt],
                    alias,
                    cid,
                    tables["Serif"][pair][2],
                )
            )
    with (out / "ties.tsv").open("w", encoding="utf8", newline="") as fp:
        w = csv.writer(fp, delimiter="\t", lineterminator="\n")
        w.writerow(("style", "base", "mj_a", "mj_b", "identical_conditions"))
        w.writerows(warnings)
    specimen(fonts, tables, mj, out)
    report = {
        "IVD": IVD_SHA,
        "GlyphWiki": DUMP_SHA,
        "fonts": reports,
        "table": sha(out / "candidates.tsv"),
    }
    (out / "audit.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    print(reports)
    return tables


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("fonts", "ivd", "dump", "output"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    audit(a.fonts, a.ivd, a.dump, a.output)


if __name__ == "__main__":
    main()
