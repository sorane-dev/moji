"""A small print proof of the special cases with the actual finished glyphs."""

from __future__ import annotations

import freetype as ft
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

from noto_parts import check

from .static import VERSION
from .supplements import ADMIN, identities, raster


def proof(folder, extra, out):
    sans = folder / "NotoSansCJK-Regular.ttc"
    page = Image.new("RGB", (1540, 1660), "#f6f5ef")
    draw = ImageDraw.Draw(page)
    ink, green, light = "#132b30", "#00655c", "#52666a"

    def text(x, y, msg, n=23, color=ink, anchor="ls"):
        draw.text(
            (x, y), msg, font=ImageFont.truetype(sans, n), anchor=anchor, fill=color
        )

    def cell(face, c, x, y, size=110):
        area = Image.fromarray(raster(face, c, size))
        check(area.getbbox() is not None, "Empty sample")
        page.paste(ink, (x - area.width // 2, y - area.height // 2), area)

    fonts = {
        (s, i): ft.Face(str(out / f"BunsenStudy{s}-Regular.otc"), index=i)
        for s in ("Sans", "Serif")
        for i in (0, 1)
    }
    source = ft.Face(str(extra / ADMIN))
    with TTFont(extra / ADMIN, lazy=True) as font:
        gc = {name: c for c, name in identities(font).items()}
    text(54, 55, "BUNSEN    /    STUDY     " + VERSION, 20, green)
    text(1486, 55, "REGULAR    400      •      MJ    /    GJ", 20, green, "rs")
    text(52, 119, "変体仮名と GJ の崩し字", 48)
    draw.line((54, 151, 1486, 151), ink, 2)

    def block(y, heading, note, labels, rows):
        text(54, y, heading, 29)
        text(1486, y - 2, note, 21, light, "rs")
        for i, label in enumerate(labels):
            text(319 + 155 * i, y + 51, label, 20, green, "ms")
        for j, (title, face, codes) in enumerate(rows):
            top = y + 69 + 146 * j
            draw.rounded_rectangle((54, top, 1486, top + 139), 8, "white")
            text(78, top + 78, title, 24, green if title == "行政原字" else ink)
            for i, c in enumerate(codes):
                x = 319 + 155 * i
                draw.line((x - 78, top + 16, x - 78, top + 123), "#dce4df")
                cell(face, c, x, top + 69)

    nums = (541, 544, 545, 547, 613, 632, 658, 683)
    ids = [f"GJ{n:06d}" for n in nums]
    gj = [gc[n] for n in ids]
    block(
        201,
        "01    GJ 面の比較",
        "左の 4 字は変体仮名の記載あり。右の 4 字は字形から選んだ候補",
        ids,
        [
            ("行政原字", source, gj),
            ("試作明朝", fonts["Serif", 1], gj),
            ("試作ゴシック", fonts["Sans", 1], gj),
        ],
    )
    kana = (0x1B001, 0x1B002, 0x1B017, 0x1B019, 0x1B08E, 0x1B098, 0x1B0C1, 0x1B11E)

    def rows(cps):
        return [
            ("試作明朝", fonts["Serif", 0], cps),
            ("試作ゴシック", fonts["Sans", 0], cps),
        ]

    block(
        770,
        "02    MJ 面の変体仮名等",
        "Noto Serif と Noto Sans の変体仮名等 286 字から。各書体の本文に合わせて字面を調整",
        [f"U+{c:X}" for c in kana],
        rows(kana),
    )
    codes = [
        0x100243,
        0x100245,
        0x1002AA,
        0x1002AB,
        0x1B0C1,
        0x1002F2,
        0x1002F3,
        0x100242,
    ]
    block(
        1192,
        "03    濁点と半濁点",
        "左から 3 字目と 4 字目は本体と濁点を個別に配置。右端はカタカナの小書きフと半濁点",
        [f"U+{c:X}" for c in codes],
        rows(codes),
    )
    draw.line((54, 1584, 1486, 1584), ink)
    text(
        54,
        1627,
        "GJ 番号は行政事務標準文字の図形名です。候補は字種や読みを確定するものではありません。",
        20,
        light,
    )
    text(1486, 1627, "文選試作     /     字形見本", 19, green, "rs")
    page.save(out / "cursive.png")
