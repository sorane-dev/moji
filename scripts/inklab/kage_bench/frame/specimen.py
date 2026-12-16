"""Set one proof of the three compiled #62 MJ styles. No teacher outlines."""

from argparse import ArgumentParser
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

EXT = {"ttf": "TrueType", "otf": "OpenType / CFF"}
BODY = "#142b30"
SUB = "#4a6567"


def proof(folder, ext):
    html = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1260 820" width="1260" height="820" role="img" aria-labelledby="title desc">',
        '<title id="title">文選明朝の細字・標準・太字</title>',
        '<desc id="desc">同じ原稿から出力した十、丁、永、鬱の実際の輪郭。「一」の鱗と「丁」のはねも同じ大きさで拡大しています。</desc>',
        '<rect width="1260" height="820" fill="#fcfaf4"/>',
        '<g font-family="Noto Sans CJK JP, Hiragino Sans, Yu Gothic, sans-serif">',
    ]

    def txt(x, y, value, size=20, color=BODY, anchor="start", weight=500):
        html.append(
            f'<text x="{x}" y="{y}" fill="{color}" font-weight="{weight}" font-size="{size}" text-anchor="{anchor}">{value}</text>'
        )

    def rule(y):
        html.append(f'<path d="M40 {y}H1220" stroke="#cfd6cf"/>')

    txt(40, 56, "文選明朝", 32, weight=700)
    txt(222, 55, "同じ原稿から、三つの太さを組む", 23)
    txt(1220, 53, "MJ    /    " + EXT[ext], 19, SUB, "end")
    rule(85)
    for x, v in zip(
        [50, 284, 437, 590, 755, 952, 1143],
        ["ウェイト", "縦と横", "はね", "筆画", "内白", "一　鱗", "丁　はね"],
        strict=True,
    ):
        txt(x, 131, v, 19, SUB, "start" if x == 50 else "middle")
    for i, (ink, role) in enumerate(
        [("Light", "細字"), ("Regular", "標準"), ("Medium", "中太")]
    ):
        key = ink + "-" if i != 1 else ""
        with TTFont(folder / f"BunsenMincho-{key}MJ.{ext}") as face:
            if face["OS/2"].usWeightClass != 300 + i * 100:
                raise ValueError("mismatched static weight")
            size = face["head"].unitsPerEm
            base = face["hhea"].ascent
            mapping = face.getBestCmap()
            glyphs = face.getGlyphSet()

            def glyph(
                c,
                x,
                y,
                scale,
                tint=BODY,
                ox=100,
                oy=100,
                *,
                glyphs=glyphs,
                mapping=mapping,
                base=base,
                size=size,
            ):
                pen = SVGPathPen(glyphs)
                glyphs[mapping[ord(c)]].draw(pen)
                dy = base * scale / size
                path = pen.getCommands()
                t = f"translate({x - ox * scale / 200:g},{y + dy - oy * scale / 200:g}) scale({scale / size:.8g},{-scale / size:.8g})"
                html.append(f'<path d="{path}" fill="{tint}" transform="{t}"/>')

            y = 253 + i * 197
            rule(y - 98)
            txt(50, y - 9, role, 25, weight=700)
            txt(50, y + 28, f"{300 + i * 100}   {ink}", 18, SUB)
            for c, x in zip("十丁永鬱", [284, 437, 590, 755], strict=True):
                glyph(c, x, y, 134)
            for x, c, ox, oy in [(952, "一", 168, 98), (1143, "丁", 85, 172)]:
                left = x - 76
                top = y - 65
                uid = f"clip{x}-{i}"
                html.append(
                    f'<rect x="{left}" y="{top}" width="152" height="130" fill="#ecf1e9"/>'
                )
                html.append(
                    f'<clipPath id="{uid}"><rect x="{left}" y="{top}" width="152" height="130"/></clipPath><g clip-path="url(#{uid})">'
                )
                glyph(c, x, y, 530, "#106156", ox, oy)
                html.append("</g>")
    rule(745)
    txt(40, 791, "原稿と部品の位置は共通。右の二列は同じ場所を約4倍に拡大。", 18, SUB)
    txt(1220, 791, "mincho-v6   /   300 · 400 · 500", 18, SUB, "end")
    return "\n".join([*html, "</g></svg>"]) + "\n"


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--ext", choices=EXT, default="ttf")
    args = p.parse_args()
    args.out.write_text(proof(args.folder, args.ext))
