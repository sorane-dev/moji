"""Typeset the release sample with the actual distributed collection only."""

import argparse
import ctypes
import json
from functools import lru_cache
from pathlib import Path

import freetype as ft
import uharfbuzz as hb
from PIL import Image, ImageDraw

if __package__:
    from .gothic_release import FILENAME, VERSION, digest, require
else:
    from gothic_release import FILENAME, VERSION, digest, require
W, H = 1760, 2290
paper = "#fbfaf4"
ink = "#172f36"
pine = "#056554"
grey = "#466168"
copper = "#a54027"
faint = "#d2ddd6"


def specimen(folder):
    """Render the distribution file, including selectors and the GJ private-use face."""
    image = Image.new("RGB", (W, H), paper)
    draw = ImageDraw.Draw(image)
    file = folder / FILENAME
    out = folder / "specimen.png"
    blob = file.read_bytes()
    faces = [hb.Face(blob, index=i) for i in (0, 1)]
    log = []

    @lru_cache(None)
    def load(i, w):
        face = ft.Face(str(file), index=i)
        face.set_var_design_coords([w])
        f = hb.Font(faces[i])
        f.set_variations({"wght": w})
        return face, f, faces[i].upem

    def text(x, y, string, size, weight=400, color=ink, anchor="l", spacing=0, index=0):
        face, f, em = load(index, weight)
        buf = hb.Buffer()
        buf.add_str(string)
        buf.guess_segment_properties()
        buf.language = "ja"
        hb.shape(f, buf)
        ids = [item.codepoint for item in buf.glyph_infos]
        require(ids and min(ids) > 0, "Missing " + repr(string))
        log.append(
            {"string": string, "gids": ids, "px": size, "weight": weight, "face": index}
        )
        scale = size / em
        width = (
            sum(pos.x_advance for pos in buf.glyph_positions) * scale
            + (len(ids) - 1) * spacing
        )
        if anchor == "c":
            x -= width / 2
        if anchor == "r":
            x -= width
        face.set_pixel_sizes(size, size)
        for i, pos in zip(ids, buf.glyph_positions, strict=True):
            face.load_glyph(
                i, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP
            )
            s = face.glyph
            b = s.bitmap
            if b.width and b.rows:
                require(b.pixel_mode == ft.FT_PIXEL_MODE_GRAY, "Non-grayscale example")
                mask = Image.frombytes(
                    "L",
                    (b.width, b.rows),
                    ctypes.string_at(b._FT_Bitmap.buffer, b.rows * b.pitch),
                    "raw",
                    "L",
                    b.pitch,
                )
                left = round(x + pos.x_offset * scale) + s.bitmap_left
                top = round(y + size * 0.372 - pos.y_offset * scale) - s.bitmap_top
                require(
                    left >= 0
                    and top >= 0
                    and left + b.width <= W
                    and top + b.rows <= H,
                    "Out of frame " + repr(string),
                )
                image.paste(color, (left, top, left + b.width, top + b.rows), mask)
            x += pos.x_advance * scale + spacing
        return width

    def line(y, x0=80, x1=W - 80, color=faint, w=2):
        draw.line((x0, y, x1, y), fill=color, width=w)

    def heading(y, no, label, right):
        text(80, y, no, 28, 600, copper, spacing=2)
        text(169, y, label, 35, 600, ink)
        text(W - 80, y, right, 23, 400, grey, anchor="r", spacing=1)
        line(y + 42)

    def iv(s, v):
        return s + chr(v)

    draw.rectangle((0, 0, W, 448), fill=ink)
    text(83, 67, "BUNSEN   GOTHIC", 29, 500, "#d9ebe4", spacing=6)
    text(W - 81, 68, "VERSION   " + VERSION, 27, 400, "#eaf6e6", anchor="r", spacing=4)
    line(119, color="#598078")
    title = "文選ゴシック"
    text(W / 2, 272, title, 241, 510, paper, anchor="c", spacing=21)
    draw.rectangle((80, 445, 239, 454), fill="#e4774d")
    heading(536, "01", "太さを変えて組む", "可変ウェイト   300 – 700")
    for j, (weight, label) in enumerate(
        (
            (300, "Light"),
            (400, "Regular"),
            (500, "Medium"),
            (600, "SemiBold"),
            (700, "Bold"),
        )
    ):
        y = 650 + j * 109
        text(81, y, str(weight), 29, 500, pine)
        text(171, y, label, 27, 400, grey)
        text(367, y, "海辺の町に、朝の光が差す。", 94, weight, ink, spacing=3)
    heading(1205, "02", "人名と地名", "MJ 面    ／    標準 400")
    text(
        79,
        1336,
        "齋藤　渡"
        + iv("邊", 0xE0109)
        + "　"
        + iv("葛", 0xE0102)
        + "西　"
        + iv("濱", 0xE0102)
        + "田　松﨑",
        106,
        400,
        ink,
        spacing=2,
    )
    text(81, 1453, "古い地図を開くと、川沿いに並ぶ家々の名が読める。", 48, 400, ink)
    text(
        81,
        1526,
        "橋のたもとの「渡邊商店」から、石段を上った先の「葛西書房」まで。",
        42,
        400,
        ink,
    )
    draw.rectangle((0, 1612, W, 1946), fill="#e4efe7")
    text(80, 1666, "03", 28, 600, copper, spacing=2)
    text(169, 1666, "異体字を選ぶ", 35, 600)
    text(W - 80, 1666, "同じ基底文字に異なるセレクタを指定", 23, 400, grey, anchor="r")
    for j, (ch, cps) in enumerate(
        [
            ("邉", [0xE0110, 0xE0111, 0xE0112, 0xE0113]),
            ("葛", [0xE0102, 0xE0104, 0xE0105, 0xE0106]),
            ("龍", [0xE0104, 0xE0105, 0xE0106, 0xE0107]),
        ]
    ):
        if j:
            draw.line((70 + 548 * j, 1737, 70 + 548 * j, 1896), fill="#bed0c5", width=2)
        for k, vs in enumerate(cps):
            x = 135 + j * 548 + k * 130
            text(x, 1790, iv(ch, vs), 103, 400, ink, anchor="c")
            text(x, 1890, f"U+{vs:X}", 22, 400, pine, anchor="c")
    for i in range(3):
        last = [
            a["gids"] for a in log if a["px"] == 103 and a["string"][0] == "邉葛龍"[i]
        ]
        require(
            len(last) == 4 and len({n[0] for n in last if len(n) == 1}) == 4,
            "Repeated variant",
        )
    heading(2016, "04", "GJ 面の字形", "私用領域    ／    標準 400")
    for j, i in enumerate([0, 1, 2, 6, 9, 11, 12, 18, 31, 45, 71, 108]):
        x = 142 + j * 134
        text(x, 2142, chr(0x100000 + i), 92, 400, ink, anchor="c", index=1)
        text(x, 2230, f"U+{0x100000 + i:X}", 19, 400, grey, anchor="c")
    require(len(log) == 81, "Missing specimen rows")
    image.save(out, optimize=True)
    load.cache_clear()
    (folder / "specimen.json").write_text(
        json.dumps(
            {"font": digest(file), "png": digest(out), "version": VERSION, "runs": log},
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    args = parser.parse_args()
    print(specimen(args.release))


if __name__ == "__main__":
    main()
