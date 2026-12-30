"""Typeset the finished members with explicit glyph selection and no fallback."""

from __future__ import annotations

import freetype as ft
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

from bunsen_gothic.gothic_quality import render
from noto_parts import ADDITIONS, HASHES, check, original, unicode_map

from .donors import recipes
from .repertoire import mapping
from .static import VERSION


def typeset(folder, out, reports):
    page = Image.new("RGB", (1520, 1292), "#f5f4ee")
    draw = ImageDraw.Draw(page)
    ink, green, quiet, line = "#142a2d", "#006959", "#465c60", "#d6dedb"
    sans = folder / "NotoSansCJK-Regular.ttc"

    def label(x, y, value, sz=21, color=ink, anchor="ls", font=sans):
        draw.text(
            (x, y), value, font=ImageFont.truetype(font, sz), anchor=anchor, fill=color
        )

    def glyph(face, gid, x, y, sz, color=ink):
        check(gid > 0, "Missing specimen glyph")
        mask = render(face, gid, sz, baseline=round(sz * 0.88))
        page.paste(color, (x - sz // 2, y), Image.fromarray(mask))

    label(56, 57, f"BUNSEN   /   STUDY     {VERSION}", 20, green)
    label(1464, 57, "REGULAR    400     •     MJ", 19, green, "rs")
    label(54, 124, "文選試作　ゴシックと明朝の部品を比べる", 44)
    draw.line((56, 155, 1464, 155), ink, 2)
    label(56, 201, "Noto の二字から組み直した漢字", 27)
    label(1464, 199, "下段は部品の出典。「的」は横画を取った異体字", 21, quiet, "rs")
    chars = "𠮭𣳘𡷖𡥎𭻌"
    for j, ch in enumerate(chars):
        label(351 + 246 * j, 256, f"U+{ord(ch):05X}", 21, green, "ms")
    for k in range(2):
        y = 279 + 218 * k
        draw.rounded_rectangle((56, y, 1464, y + 207), 7, fill="white")
        for j in range(5):
            x = 228 + 246 * j
            draw.line((x, y + 20, x, y + 187), line)
    label(56, 760, "「湮」の異体字", 28)
    label(1464, 758, "つくりにある縦画と折れの違い", 21, quiet, "rs")
    draw.line((56, 787, 1464, 787), ink)
    for j, note in enumerate(
        ("縦画が下まで通る", "折れが枠から離れる", "折れが枠につながる")
    ):
        x = 293 + 198 * j
        label(x, 831, "U+6E6E U+E010" + str(j + 2), 17, green, "ms")
        label(x, 865, note, 18, quiet, "ms")
    draw.line((837, 821, 837, 1194), line, 2)
    label(885, 832, "本文での見え方", 23, green)
    for k, style in enumerate(HASHES):
        path = out / reports[style]["output"]
        source = ft.Face(str(folder / f"Noto{style}CJK-Regular.ttc"), index=0)
        with original(folder, style) as donor:
            alternate = donor.getGlyphID(unicode_map(donor)[ord("的"), 0xE0101])
        plan = recipes(style)
        ref = ft.Face(str(path), index=0)
        with TTFont(path, fontNumber=0, lazy=True) as f:
            m = mapping(f)
            y = 279 + 218 * k
            title = ("ゴシック", "明朝")[k]
            label(83, y + 93, title, 26)
            label(83, y + 133, style, 22, green)
            for j, ch in enumerate(chars):
                x = 351 + 246 * j
                glyph(ref, f.getGlyphID(m[ord(ch),]), x, y + 9, 134)
                pair = (
                    tuple(map(ord, ADDITIONS[ch]))
                    if ch in ADDITIONS
                    else tuple(q[0] for q in plan[ord(ch)])
                )
                for cp, dx in zip(pair, (-42, 42), strict=True):
                    gid = alternate if cp == ord("的") else source.get_char_index(cp)
                    glyph(source, gid, x + dx, y + 154, 39, green)
                label(x, y + 181, "+", 20, quiet, "ms")
            y = 892 + 157 * k
            label(73, y + 77, title, 25)
            for j in range(3):
                glyph(ref, f.getGlyphID(m[0x6E6E, 0xE0102 + j]), 293 + 198 * j, y, 128)
            for dy, phrase, sz in (
                (54, "日本語の書体を比べる。", 45),
                (112, "地名が湮滅しても、記録は残る。", 32),
            ):
                check(all((ord(ch),) in m for ch in phrase), "Missing text")
                label(884, y + dy, phrase, sz, font=path)
    draw.line((56, 1217, 1464, 1217), line, 2)
    label(
        56,
        1262,
        "字形の出典　Noto Sans CJK JP  /  Noto Serif CJK JP  /  文選 KAGE",
        19,
        quiet,
    )
    label(1464, 1262, "試作版　　字形の校正は継続中", 19, quiet, "rs")
    page.save(out / "specimen.png")
