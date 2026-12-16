"""Two local proofs made entirely from the measured TTF outlines.

Generate a fixed-size still for Markdown and an SVG for the print report.
Do not require the encoded ideographs to be present in system fonts.
"""

import os
from xml.etree import ElementTree as ET

from . import HOME, read, require

PAPER = "#faf8f2"
INK = "#202827"
TEAL = "#006b61"
RED = "#bb462d"
LINE = "#c8cabc"
SUB = "#485754"
W, H = 1216, 790
SANS = '"Noto Sans CJK JP","Hiragino Sans",sans-serif'
SERIF = '"Noto Serif CJK JP","Hiragino Mincho ProN",serif'


def add(parent, tag, **fields):
    return ET.SubElement(
        parent, tag, {k.replace("_", "-"): str(v) for k, v in fields.items()}
    )


def words(parent, x, y, s, size=21, weight=500, color=INK, font=SANS, **attrs):
    add(
        parent,
        "text",
        x=x,
        y=y,
        font_size=size,
        font_family=font,
        font_weight=weight,
        fill=color,
        **attrs,
    ).text = s


def outline(root, key, ink):
    em, asc, d = ink
    k = 1000 / em
    add(
        root,
        "path",
        id=key,
        d=d,
        transform=f"matrix({k} 0 0 {-k} 0 {asc * k})",
        fill=INK,
    )


def specimen(root, defs, pos, label, case, region, text, status, held):
    y = 169 + pos * 280
    color = RED if held else TEAL
    x0, y0, w, h = region
    measure = next(iter(case["measure"].values()))
    for col, name in enumerate(("original", "median", "joint")):
        key = f"g{pos}{col}"
        outline(defs, key, case["ink"][name])
        if not col:
            all_ = add(
                root,
                "svg",
                x=48,
                y=y - 5,
                width=154,
                height=154,
                viewBox="0 0 1000 1000",
            )
            add(all_, "use", href="#" + key)
            add(
                all_,
                "rect",
                x=x0,
                y=y0,
                width=w,
                height=h,
                stroke=RED,
                stroke_width=14,
                fill="none",
            )
            words(root, 48, y + 175, label, 19, 600)
            words(root, 48, y + 207, status, 20, 600, color)
        a = 270 + col * 312
        add(root, "rect", x=a, y=y, width=284, height=164, fill="white", stroke=LINE)
        s = add(
            root,
            "svg",
            x=a,
            y=y,
            width=284,
            height=164,
            viewBox=f"{x0} {y0} {w} {h}",
            overflow="hidden",
        )
        add(s, "use", href="#" + key)
        t = measure[name]
        ((x, v), (u, z)) = t["witness"]
        r = t["diameter"] / 2
        require(
            x0 <= min(x, u) <= max(x, u) <= x0 + w
            and y0 <= min(v, z) <= max(v, z) <= y0 + h,
            "witness out of view",
        )
        point = {"cx": (x + u) / 2, "cy": (v + z) / 2}
        add(
            s,
            "circle",
            **point,
            r=max(3.5, r),
            stroke=RED,
            stroke_width=1.4,
            fill=RED,
            fill_opacity=".18",
        )
        add(
            s,
            "path",
            d=f"M{x} {v}L{u} {z}",
            stroke=RED,
            stroke_width=1.35,
            stroke_linecap="round",
        )
        words(
            root, a + 142, y + 202, f"{2 * r:.2f}", 27, 600, INK, text_anchor="middle"
        )
    words(root, 270, y + 240, text, 19, 500, SUB)
    add(root, "path", d=f"M48 {y + 260}H1168", stroke=LINE)


def draw():
    page = ET.Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        width=str(W),
        height=str(H),
        viewBox=f"0 0 {W} {H}",
    )
    defs = add(page, "defs")
    add(page, "title").text = "右の壁と鱗の距離をどこまで空けるか"
    add(page, "rect", width=W, height=H, fill=PAPER)
    words(page, 46, 63, "鱗をどこに置くか", 38, 700, INK, SERIF)
    words(
        page,
        1168,
        60,
        "文選明朝  ／  Regular  ／  TrueType",
        20,
        500,
        SUB,
        text_anchor="end",
    )
    add(page, "path", d="M48 92H1168", stroke=INK, stroke_width=2)
    words(page, 48, 137, "元の字形", 21, 600)
    for i, t in enumerate(("現行の描画", "一律の寸法", "周囲から推定")):
        words(
            page,
            412 + i * 312,
            137,
            t,
            21,
            600,
            TEAL if i == 2 else INK,
            text_anchor="middle",
        )
    glyphs = read(HOME / "proofs/Regular-ttf-MJ.json")["details"]
    plan = read(HOME / "plans/reasons.json")["chosen"]
    a, b = "jmj-047991", "jmj-013152"
    require(a in plan and b not in plan, "check the decision before publication")
    specimen(
        page,
        defs,
        0,
        "MJ047991",
        glyphs[a],
        (644, 326, 284, 164),
        "右にわずかに残った隙間が開き、いちばん狭い所が鱗の上に移る。",
        "試し刷りへ",
        False,
    )
    specimen(
        page,
        defs,
        1,
        "日  +  E0102",
        glyphs[b],
        (569, 379, 284, 164),
        "もともと必要な空きがある。大きく開く案は保留し、元の形を残す。",
        "現行を維持",
        True,
    )
    words(
        page,
        48,
        754,
        "数値は中の横画を回り込める円の直径（全角 1,000）。赤は最も狭い所。小さな印は拡大。",
        19,
        500,
        SUB,
    )
    return ET.tostring(page, encoding="utf-8")


def main():
    from playwright.sync_api import sync_playwright

    svg = HOME / "place.svg"
    svg.write_bytes(draw() + b"\n")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome")
        )
        page = browser.new_page(
            viewport={"width": W, "height": H}, device_scale_factor=1.5
        )
        page.goto(svg.resolve().as_uri())
        page.evaluate("document.fonts.ready")
        require(page.locator("svg").count() == 9, "invalid SVG")
        page.screenshot(path=svg.with_suffix(".png"))
        browser.close()


if __name__ == "__main__":
    main()
