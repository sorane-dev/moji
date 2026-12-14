"""Print real shaped strings at an explicit size, including GPOS positions."""

from ctypes import string_at
import math

import freetype as ft
from PIL import Image
import numpy as np
import uharfbuzz as hb

from bearings_data import shapes


def shape(font, text, vertical=False, proportional=False, extra=None):
    b = hb.Buffer()
    b.add_str(text)
    b.direction = "ttb" if vertical else "ltr"
    b.language = "ja"
    b.script = "kana"
    options = dict(
        palt=proportional and not vertical, vpal=proportional and vertical, kern=False, vkrn=False
    )
    hb.shape(font, b, options | (extra or {}))
    units = font.face.upem
    sequence = []
    cursor = np.array([0.5, 0.0] if vertical else [0.0, 0.88])
    for g, p in zip(b.glyph_infos, b.glyph_positions, strict=True):
        if g.codepoint == 0:
            raise ValueError("出力にない字です　" + text[g.cluster : g.cluster + 1])
        pos = cursor + np.array([p.x_offset, -p.y_offset]) / units
        delta = np.array([p.x_advance, -p.y_advance]) / units
        sequence.append(
            dict(
                gid=int(g.codepoint),
                cluster=int(g.cluster),
                xy=pos.tolist(),
                advance=delta.tolist(),
            )
        )
        cursor += delta
    return sequence, float(cursor[int(vertical)])


def print_line(
    path, text, size=96, vertical=False, proportional=False, extra=None, pad=0.13, scan=False
):
    font = shapes(path)
    records, length = shape(font, text, vertical, proportional, extra)
    margins = math.ceil(size * pad)
    h, w = size, math.ceil(length * size)
    if vertical:
        h, w = w, h
    h += margins * 2
    w += margins * 2
    surface = np.zeros((h, w), np.uint8)
    face = ft.Face(str(path))
    face.set_pixel_sizes(0, size)
    identity = ft.Matrix(65536, 0, 0, 65536)
    total = 0
    clipped = 0
    for record in records:
        tx, ty = [v * size for v in record["xy"]]
        dx, dy = round(tx), round(ty)
        face.set_transform(identity, ft.Vector(round((tx - dx) * 64), round((dy - ty) * 64)))
        face.load_glyph(
            record["gid"],
            ft.FT_LOAD_RENDER
            | ft.FT_LOAD_NO_HINTING
            | ft.FT_LOAD_NO_AUTOHINT
            | ft.FT_LOAD_NO_BITMAP,
        )
        g = face.glyph
        bm = g.bitmap
        if not bm.width or not bm.rows:
            continue
        x = margins + dx + g.bitmap_left
        y = margins + dy - g.bitmap_top
        raw = np.frombuffer(
            string_at(bm._FT_Bitmap.buffer, bm.rows * bm.pitch), dtype="uint8"
        ).reshape(bm.rows, bm.pitch)[:, : bm.width]
        r1 = max(0, y)
        r2 = min(h, y + bm.rows)
        c1 = max(0, x)
        c2 = min(w, x + bm.width)
        if c1 >= c2 or r1 >= r2:
            clipped += 1
            continue
        glyph = raw[r1 - y : r2 - y, c1 - x : c2 - x]
        if raw.shape != glyph.shape:
            clipped += 1
        old = surface[r1:r2, c1:c2]
        if scan:
            total += int(((old > 127) & (glyph > 127)).sum())
        old[:] = 255 - ((255 - glyph).astype(np.uint16) * (255 - old) + 127) // 255
    return surface, dict(
        ppem=size,
        vertical=vertical,
        proportional=proportional,
        advance=length,
        overlaps=total,
        clipped=clipped,
        glyphs=records,
    )


def proofs(out, path, text, size=88, extra=None):
    reports = {}
    for vertical in (False, True):
        for space in (False, True):
            key = ("vert" if vertical else "horiz") + ("-prop" if space else "-full")
            x, r = print_line(path, text, size, vertical, space, extra, scan=True)
            Image.fromarray(255 - x).save(out / (key + ".png"))
            reports[key] = r
    return reports
