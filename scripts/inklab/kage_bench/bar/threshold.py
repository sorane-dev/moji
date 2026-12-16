"""Where one and only one 9 px sample changed the binary decision."""

import os
from xml.etree import ElementTree as ET

from playwright.sync_api import sync_playwright

from . import HOME, read, require
from .comparison import outcomes
from .plate import INK, LINE, PAPER, RED, SERIF, SUB, TEAL, add, words

W, H = 1220, 764


def load_case(fmt):
    name = "jgj-001224/" + fmt
    e = "Regular-chromium"
    controls = []
    for group in ["checks-constant", "checks"]:
        folder = HOME / group
        counts = read(folder / (e + ".json"))["samples"][name][0]
        pixels = read(folder / (e + "-pixels.json"))[name][0]
        require(counts["size"] == 9 and len(pixels[0]) == 15, "different resolution")
        controls.append((counts, pixels))
    (a, (old, fixed)), (b, (src, net)) = controls
    require(old == src, "unmatched original")
    change = outcomes(a["events"], b["events"])
    require(
        change == [[64, "white", 3, "gained" if fmt == "ttf" else "lost"]],
        "different outcome",
    )
    keys = [
        (x, y)
        for y in range(15)
        for x in range(15)
        if (fixed[y][x] < 64) != (net[y][x] < 64)
    ]
    require(keys == [(9, 9)], "different threshold")
    return old, fixed, net


def draw():
    page = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "viewBox": f"0 0 {W} {H}",
            "width": str(W),
            "height": str(H),
            "lang": "ja",
        },
    )
    add(page, "rect", width=W, height=H, fill=PAPER)
    words(page, 39, 46, "文選明朝　／　GJ001224", 19, 600, TEAL)
    words(
        page,
        1180,
        46,
        "Regular　　Chrome　　ヒントなし",
        19,
        500,
        SUB,
        text_anchor="end",
    )
    words(page, 36, 107, "9 px で、同じ一画の判定が逆になる。", 43, 650, INK, SERIF)
    anchors = (285, 535, 785)
    for x, c in zip(anchors, ["元の印字", "固定案", "学習案"], strict=True):
        words(page, x, 165, c, 21, 650, INK, text_anchor="middle")
    words(page, 944, 165, "白の領域 3", 21, 650)
    for y in [181, 422, 661]:
        add(page, "path", d=f"M38 {y} h1140", stroke=LINE)
    for j, (k, label) in enumerate([("ttf", "TTF"), ("otf", "CFF")]):
        y = 210 + 239 * j
        pix = load_case(k)
        words(page, 41, y + 98, label, 38, 650, INK, SERIF)
        for i, (x, p) in enumerate(zip(anchors, pix, strict=True)):
            canvas = add(page, "g", transform=f"translate({x - 90} {y})")
            for b, row in enumerate(p):
                for a, v in enumerate(row):
                    if not (3 <= a < 12 and 3 <= b < 12):
                        require(v == 0, "clipped proof")
                        continue
                    add(
                        canvas,
                        "rect",
                        x=(a - 3) * 20,
                        y=(b - 3) * 20,
                        width=20,
                        height=20,
                        fill="#" + f"{255 - v:02x}" * 3,
                    )
            add(
                canvas,
                "rect",
                x=0,
                y=0,
                width=180,
                height=180,
                stroke=LINE,
                fill="none",
            )
            shade = TEAL if p[9][9] < 64 else RED
            add(
                canvas,
                "rect",
                x=118,
                y=118,
                width=24,
                height=24,
                stroke=shade,
                stroke_width=4,
                fill="none",
            )
            add(
                canvas,
                "path",
                d="M142 130 h22 l21 -20 h5",
                stroke=shade,
                stroke_width=2,
                fill="none",
            )
            words(canvas, 193, 115, str(p[9][9]), 18, 680, shade)
        color = [TEAL, RED][j]
        words(
            page,
            944,
            y + 65,
            str(pix[1][9][9]) + " → " + str(pix[2][9][9]),
            34,
            600,
            color,
        )
        words(
            page, 944, y + 107, ["白を区別できる", "白の区別を失う"][j], 23, 620, color
        )
        words(page, 944, y + 146, ["境を下回る", "境を上回る"][j], 18, 500, SUB)
    words(
        page,
        39,
        702,
        "固定案から学習案へ替えると、枠の一画素だけが濃さ 64 の境をまたぎます。白は 0、黒は 255 です。",
        20,
        550,
    )
    words(
        page,
        39,
        739,
        "実際に出力したフォントの印字を拡大。9 px の一例で、すべての大きさや人の見え方を表すものではありません。",
        18,
        500,
        SUB,
    )
    return ET.tostring(page, encoding="utf-8")


def main():
    svg = HOME / "threshold.svg"
    svg.write_bytes(draw() + b"\n")
    with sync_playwright() as pw:
        b = pw.chromium.launch(
            executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome")
        )
        p = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1.5)
        p.goto(svg.resolve().as_uri())
        p.evaluate("document.fonts.ready")
        require(
            p.evaluate(
                "()=>[...document.querySelectorAll('text')].every(el=>el.getBoundingClientRect().right<innerWidth)"
            ),
            "overflow",
        )
        p.screenshot(path=svg.with_suffix(".png"))
        b.close()


if __name__ == "__main__":
    main()
