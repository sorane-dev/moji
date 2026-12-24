"""Render the fixed specimens for /bunsen/ from the actual, unhinted OTCs.

Publish raster plates, numeric measurements and a single point's motion.
No font, text lookup service or neural network is needed by the reader.
"""

import argparse
import ctypes
import json
from pathlib import Path

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image

from bunsen_families import EDITIONS, WEIGHTS
from duo_otc import digest, require

FAMILIES = (EDITIONS[0], EDITIONS[2], EDITIONS[3])
GLYPHS = "口永葛齋"
EM = 288
PER_SHEET = 48
COLS = 4
PAPER = "春の光、秋の月。"


def face(file, size, index=0):
    obj = ft.Face(str(file), index)
    obj.set_pixel_sizes(size, size)
    return obj


def ink(font, char, weight, padding=0):
    font.set_var_design_coords([weight])
    gid = font.get_char_index(ord(char))
    require(gid != 0, "missing " + char)
    font.load_glyph(
        gid, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP
    )
    slot = font.glyph
    bitmap = slot.bitmap
    require(
        bitmap.pitch > 0 and bitmap.pixel_mode == ft.FT_PIXEL_MODE_GRAY,
        "expected 8-bit coverage",
    )
    data = ctypes.string_at(bitmap._FT_Bitmap.buffer, bitmap.rows * bitmap.pitch)
    buf = np.frombuffer(data, np.uint8).reshape(bitmap.rows, bitmap.pitch)[
        :, : bitmap.width
    ]
    size = font.size.y_ppem
    a = np.zeros((size + 2 * padding,) * 2, np.uint8)
    x = slot.bitmap_left + padding
    y = round(size * 0.88) - slot.bitmap_top + padding
    size += 2 * padding
    require(
        0 <= x <= size - bitmap.width and 0 <= y <= size - bitmap.rows,
        f"crop at {char}/{weight}",
    )
    a[y : y + bitmap.rows, x : x + bitmap.width] = buf
    return a


def widths(a):
    """Top horizontal and left vertical in 口, measured across the middle of the em."""
    mid = a.shape[0] // 2
    require(not a[mid, mid], "expected an open counter at center")
    return [
        round(float(v.sum()) * 1000 / (255 * len(a)), 2)
        for v in (a[:mid, mid], a[mid, :mid])
    ]


def plates(fonts, out):
    for e in FAMILIES:
        font = face(fonts / e.filename, 168)
        strip = np.vstack(
            [np.hstack([ink(font, ch, w) for ch in PAPER]) for w in WEIGHTS]
        )
        Image.fromarray(255 - strip).save(out / (e.stem + ".webp"), lossless=True)
    faces = [face(fonts / e.filename, EM) for e in FAMILIES]
    measurements = []
    for char in GLYPHS:
        # A 48-weight atlas never exceeds 3456 px in either direction.
        stats = []
        for pos in range(0, 401, PER_SHEET):
            n = min(PER_SHEET, 401 - pos)
            strip = np.zeros(((n + COLS - 1) // COLS * EM, 3 * COLS * EM), np.uint8)
            for j in range(n):
                y, x = divmod(j, COLS)
                weight = 300 + pos + j
                row = []
                for col, f in enumerate(faces):
                    a = ink(f, char, weight)
                    left = (x * 3 + col) * EM
                    strip[y * EM : (y + 1) * EM, left : left + EM] = a
                    # Hundredths of one percent. Ink coverage is not optical weight.
                    row.append(round(float(a.mean()) / 255 * 10000))
                    if char == "口":
                        row.extend(widths(a))
                stats.append(row)
            name = f"u{ord(char):04x}-{pos // PER_SHEET}.webp"
            path = out / name
            Image.fromarray(255 - strip).save(path, lossless=True, method=4)
            with Image.open(path) as img:
                require(np.array_equal(255 - strip, np.asarray(img.convert("L"))), name)
        measurements.append(stats)
        print(char, "at 400 and 700", stats[100], stats[400], flush=True)
    return measurements


def axes(fonts):
    result = []
    for edition in FAMILIES:
        path = fonts / edition.filename
        with TTFont(path, fontNumber=0, lazy=True) as f:
            axis = f["avar"].segments["wght"]
            (middle,) = [(x, y) for x, y in axis.items() if 0 < x < 1]
            peak = round(middle[1] * 16384)
            require(round(middle[0] * 16384) == 5461, "axis knee")
            points = []
            for char in GLYPHS:
                glyph = f.getBestCmap()[ord(char)]
                tuples = f["gvar"].variations[glyph]
                peaks = [round(v.axes["wght"][1] * 16384) for v in tuples]
                require(
                    peaks in ([-16384, 16384], [-16384, peak, 16384]),
                    "unexpected supports",
                )
                points.append({"gid": f.getGlyphID(glyph), "mid": len(tuples) == 3})
            result.append(
                {
                    "name": edition.label,
                    "peak": peak,
                    "glyphs": points,
                    "sha256": digest(path),
                }
            )
    return result


def location(fonts):
    """Track an on-curve point on the final outline, independent of the neural input."""
    path = fonts / FAMILIES[0].filename
    i = 18
    with TTFont(path, fontNumber=0, lazy=True) as f:
        char = f.getBestCmap()[ord("口")]
        coords, ends, flags = f["glyf"][char].getCoordinates(f["glyf"])
        require(
            len(coords) == 20 and list(ends) == [15, 19] and flags[i] & 1,
            "inner corner",
        )
        base = coords[i]
        _, thick = f["gvar"].variations[char]
        require(thick.axes == {"wght": (0.0, 1.0, 1.0)}, "unexpected tuple support")
        delta = thick.coordinates[i]
        require(base == (1563, 198) and delta == (-60, -7), "wrong point")
        upem = f["head"].unitsPerEm
        knee = 5461 / 16384
        peak = f["avar"].segments["wght"][knee]
    face = ft.Face(str(path))
    for weight in range(400, 701):
        face.set_var_design_coords([weight])
        face.load_char("口", ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING)
        position = (weight - 400) / 300
        ratio = (
            position * peak / knee
            if position <= knee
            else peak + (position - knee) * (1 - peak) / (1 - knee)
        )
        xy = tuple(round(b + d * ratio) for b, d in zip(base, delta, strict=True))
        require(xy == face.glyph.outline.points[i], f"point {i} at {weight}")
    return {"index": i, "upem": upem, "base": base, "delta": delta}


def same_ink(fonts, out):
    """Approximate uniform emboldening at matched area, as a controlled comparison."""
    import cv2

    f = face(fonts / FAMILIES[0].filename, 1152)
    regular, bold = [ink(f, "口", w) for w in (400, 700)]
    target = float(bold.sum())
    inner = regular
    for r in range(1, 72):
        y, x = np.ogrid[-r : r + 1, -r : r + 1]
        outer = cv2.dilate(regular, (x * x + y * y <= r * r).astype("uint8"))
        if outer.sum() >= target:
            factor = (target - float(inner.sum())) / (
                float(outer.sum()) - float(inner.sum())
            )
            even = cv2.addWeighted(inner, 1 - factor, outer, factor, 0)
            break
        inner = outer
    else:
        raise ValueError("cannot equalize coverage")
    require(abs(float(even.sum()) - target) / target < 0.0005, "unmatched ink")
    table = []
    for name, a in (("regular", regular), ("even", even), ("bold", bold)):
        print(name, widths(a), round(a.mean() / 255 * 100, 3), flush=True)
        table.append(widths(a))
        Image.fromarray(255 - a).resize((480, 480), Image.Resampling.LANCZOS).save(
            out / f"mouth-{name}.png"
        )
    return table


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("fonts", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    records = {
        "em": EM,
        "perSheet": PER_SHEET,
        "columns": COLS,
        "letters": GLYPHS,
        "families": axes(args.fonts),
        "point": location(args.fonts),
        "comparison": same_ink(args.fonts, args.out),
        "samples": plates(args.fonts, args.out),
    }
    text = json.dumps(records, separators=(",", ":"), ensure_ascii=False)
    (args.out / "plates.js").write_text(
        "window.bunsenPlates=" + text + ";\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
