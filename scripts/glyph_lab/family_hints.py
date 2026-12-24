"""Render and measure same-base glyph pairs in Bunsen Mincho Screen.

The small samples and the population counts use the same Python FreeType
library. The results are measured at an integer origin with explicit wght.
"""

import argparse
import csv
import ctypes
import json
from pathlib import Path

import freetype as ft
import numpy as np
from PIL import Image

from arc_variants import roster
from bunsen_families import EDITIONS
from duo_otc import digest, require

EXAMPLES = ((9618, 59730), (57172, 57173), (54207, 54208), (58918, 58919))
SIZES = (12, 14, 16, 24, 32, 48)
WEIGHTS = (300, 400, 473, 500, 600, 700)
MODES = (ft.FT_LOAD_NO_HINTING, ft.FT_LOAD_FORCE_AUTOHINT, ft.FT_LOAD_NO_AUTOHINT)


def pair(font, ids, px, mode):
    # Keep the same baseline and side bearings even if ink extends beyond the em.
    padding = px // 4 + 4
    side = px + 2 * padding
    image = np.zeros((2, side, side), np.uint8)
    for i, gid in enumerate(ids):
        font.load_glyph(gid, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_BITMAP | mode)
        slot = font.glyph
        bmp = slot.bitmap
        require(
            bmp.pitch == bmp.width > 0 and bmp.pixel_mode == ft.FT_PIXEL_MODE_GRAY,
            "bitmap",
        )
        buf = ctypes.string_at(bmp._FT_Bitmap.buffer, bmp.rows * bmp.width)
        x = padding + slot.bitmap_left
        y = padding + round(px * 0.88) - slot.bitmap_top
        require(0 <= x <= side - bmp.width and 0 <= y <= side - bmp.rows, "clipped")
        image[i, y : y + bmp.rows, x : x + bmp.width] = np.frombuffer(
            buf, np.uint8
        ).reshape(bmp.rows, bmp.width)
    return image, padding


def measure(font, ids, px, mode):
    (a, b), _ = pair(font, ids, px, mode)
    return int(np.abs(a.astype(np.int16) - b).max()), int(
        np.count_nonzero((a >= 128) != (b >= 128))
    )


def counts(font, pairs):
    font.set_var_design_coords([400])
    font.set_pixel_sizes(0, 192)
    clear = [ids for ids in pairs if measure(font, ids, 192, MODES[0])[0] >= 128]
    require((len(pairs), len(clear)) == (8267, 8262), "reference")
    out = {}
    for px in SIZES:
        out[px] = []
        for mode in MODES:
            font.set_pixel_sizes(0, px)
            binary = 0
            exact = []
            for ids in clear:
                peak, diff = measure(font, ids, px, mode)
                if not peak:
                    exact.append(ids)
                if not diff:
                    binary += 1
            out[px].append([binary, len(exact)])
            if px == 12 and mode == MODES[2]:
                require(set(exact) == set(EXAMPLES), "different 12 px examples")
        print(px, out[px], flush=True)
    return {"total": len(pairs), "eligible": len(clear), "counts": out}


def row(font, ids, px, mode):
    (a, b), pad = pair(font, ids, px, mode)
    # Leave one white pixel beyond each em edge. Don't hide any ink in this crop.
    r = slice(pad - 1, pad + px + 1)
    delta = np.abs(a.astype(np.int16) - b).astype(np.uint8)
    plate = np.stack((a, b, delta))
    cropped = plate[:, r, r]
    require(plate.sum() == cropped.sum(), "sample clipped")
    metrics = [int(delta.max()), int(np.count_nonzero((a >= 128) != (b >= 128)))]
    return 255 - np.hstack(cropped), metrics


def examples(font, pairs, names, dest):
    groups = []
    for i, ids in enumerate(EXAMPLES):
        font.set_var_design_coords([400])
        font.set_pixel_sizes(0, 192)
        proof, _ = row(font, ids, 192, MODES[0])
        Image.fromarray(proof).save(dest / f"variant-{i}.png")
        results = []
        for px in SIZES:
            sheets = []
            for w in WEIGHTS:
                font.set_var_design_coords([w])
                font.set_pixel_sizes(0, px)
                for mode in MODES:
                    pixels, stats = row(font, ids, px, mode)
                    sheets.append(pixels)
                    # A second row per sample keeps the local file:// proof usable
                    # without reading cross-origin canvas pixels in the browser.
                    black, other, _ = np.hsplit(pixels < 128, 3)
                    mask = np.hstack((black, other, black != other))
                    sheets.append(255 - mask.astype(np.uint8) * 255)
                    results.append(stats)
            Image.fromarray(np.vstack(sheets)).save(dest / f"hint-{i}-{px}.png")
        labels = [" ".join(f"U+{cp:04X}" for cp in seq) for seq in pairs[ids]]
        groups.append(
            {
                "ids": ids,
                "names": [names[gid] for gid in ids],
                "codes": labels,
                "stats": results,
            }
        )
    require(
        [r[0] for r in groups[0]["stats"][3:6]] == [119, 192, 0],
        "unexpected reference values",
    )
    return groups


def build(fonts, sources, out):
    require(
        ft.version() == (2, 13, 2), "use the same FreeType build as the other plates"
    )
    require(
        digest(sources)
        == "21da64afae15a5206f1b2238d751703838993b385c6c412e1e40fd0378a09f06",
        "MJ roster",
    )
    with sources.open(encoding="utf8") as stream:
        names = {
            int(r["gid"]): r["original_name"].upper()
            for r in csv.DictReader(stream, delimiter="\t")
        }
    screen = fonts / EDITIONS[1].filename
    font = ft.Face(str(screen))
    pairs = roster(screen)
    out.mkdir(exist_ok=True, parents=True)
    groups = examples(font, pairs, names, out)
    data = {
        "sha256": digest(screen),
        "sizes": SIZES,
        "weights": WEIGHTS,
        "examples": groups,
        **counts(font, pairs),
    }
    (out / "hints.js").write_text(
        "window.bunsenHints=" + json.dumps(data, separators=(",", ":")) + ";\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fonts", type=Path)
    parser.add_argument("sources", type=Path, help="MJ/sources.tsv from Bunsen Mincho")
    parser.add_argument("out", type=Path)
    build(**vars(parser.parse_args()))
