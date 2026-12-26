"""Render visual proof contact sheets for all 202 composed KAGE combining PUP glyphs."""

from __future__ import annotations

import argparse
import ctypes
import json
from pathlib import Path

import freetype as ft
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
PUP_PATH = REPO_ROOT / "data" / "backward-compat-pup.json"


def _load_label_font(size: int = 12):
    for cand in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(cand).exists():
            return ImageFont.truetype(cand, size)
    return ImageFont.load_default()


def render_glyph_bitmap(face: ft.Face, cp: int, px: int):
    face.set_pixel_sizes(0, px)
    gid = face.get_char_index(cp)
    if gid == 0:
        raise ValueError(f"missing glyph for U+{cp:06X}")
    face.load_glyph(gid, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
    g = face.glyph
    bm = g.bitmap
    buf = ctypes.string_at(bm._FT_Bitmap.buffer, abs(bm.pitch) * bm.rows) if bm.rows > 0 else b""
    return (
        bm.width,
        bm.rows,
        g.bitmap_left,
        g.bitmap_top,
        bm.pitch,
        buf,
        g.advance.x / 64.0,
    )


def render_sheet(
    otc_path: Path,
    entries: list[dict],
    weight: int,
    out_path: Path,
    cell: int = 96,
    cols: int = 15,
    px: int = 58,
    label_font=None,
) -> None:
    face = ft.Face(str(otc_path), index=1)
    face.set_var_design_coords([float(weight)])
    rows = (len(entries) + cols - 1) // cols
    pad = 20
    header = 34
    label_h = 20
    cell_h = cell + label_h
    w = pad * 2 + cols * cell
    h = header + pad * 2 + rows * cell_h
    img = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    if label_font is None:
        label_font = _load_label_font(11)
    title_font = _load_label_font(16)
    draw.text(
        (pad, 8),
        f"{otc_path.name} Face 1 (GJ)  wght={weight}  N={len(entries)}",
        fill=(20, 20, 20),
        font=title_font,
    )
    asc = int(px * 0.85)
    for idx, e in enumerate(entries):
        r, c = divmod(idx, cols)
        x0 = pad + c * cell
        y0 = header + pad + r * cell_h
        draw.rectangle([x0, y0, x0 + cell - 2, y0 + cell - 2], outline=(225, 225, 225))
        cp = int(e["pup"][2:], 16)
        bw, bh, bl, bt, pitch, buf, adv = render_glyph_bitmap(face, cp, px)
        if bw > 0 and bh > 0:
            glyph_img = Image.frombytes("L", (bw, bh), buf, "raw", "L", pitch, 1)
            # Center glyph inside cell using advance box width.
            origin_x = int(x0 + (cell - max(adv, bw)) * 0.5 + bl)
            origin_y = int(y0 + (cell - px) * 0.5 + asc - bt)
            # Draw origin baseline & em box edge lightly for Latin/wide inspection.
            alpha = glyph_img
            black = Image.new("RGB", (bw, bh), (15, 15, 20))
            img.paste(black, (origin_x, origin_y), mask=alpha)
        short = e["pup"][2:] + " " + e["kage_name"].replace("u", "")
        draw.text((x0 + 2, y0 + cell + 1), short[:14], fill=(70, 70, 70), font=label_font)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fonts_dir", type=Path)
    parser.add_argument("out_dir", type=Path)
    args = parser.parse_args()
    pup = json.loads(PUP_PATH.read_text(encoding="utf-8"))
    entries = pup["combining_pup"]
    small_font = _load_label_font(10)
    for name in ("BunsenKAGEMincho-VF.otc", "BunsenKAGEGothic-VF.otc"):
        otc = args.fonts_dir / name
        stem = name.replace("-VF.otc", "")
        for weight in (400, 700):
            render_sheet(
                otc,
                entries,
                weight,
                args.out_dir / f"{stem}_w{weight}_all202.png",
                cell=84,
                cols=15,
                px=52,
                label_font=small_font,
            )
            # Zoomed sheet for the 11 Latin/IPA/tone glyphs (U+10022A..U+100234)
            render_sheet(
                otc,
                entries[:11],
                weight,
                args.out_dir / f"{stem}_w{weight}_latin11_zoom.png",
                cell=132,
                cols=6,
                px=84,
                label_font=_load_label_font(12),
            )
            print(f"rendered {stem} wght={weight}", flush=True)


if __name__ == "__main__":
    main()
