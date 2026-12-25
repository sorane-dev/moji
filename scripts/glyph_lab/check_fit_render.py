"""Independent pixel and counter check with the released font QA renderer.
Also make the small, constant-weight index thumbnails (no fallback fonts).
"""

import argparse
import ctypes
import hashlib
from pathlib import Path
from time import monotonic

import cv2
import freetype as ft
import numpy as np

from fit_compact import COMPACT
from fit_roster import PIN, require
from pan_plan import digest, read, store

WEIGHTS = [400, 473, 300, 700]
SIZES = [24, 128]
TILE, SIDE, COUNT = 32, 16, 512


def counters(alpha):
    # Components include the ink (background label) and connected outside.
    paper = cv2.compare(alpha, 128, cv2.CMP_LT)
    paper = cv2.copyMakeBorder(paper, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=255)
    number, _ = cv2.connectedComponents(paper, connectivity=4)
    return number - 2


def thumbnail(sheet, index, render):
    pixels, x, y = render
    h, w = pixels.shape
    x, y = x + 4, y + 4
    if min(x, y) < 0 or max(x + w, y + h) > TILE:
        # Rare combining marks and overhangs. Only fit in the index, never
        # touch the common origin or the masks used to calculate scores.
        scale = min(1, (TILE - 2) / max(w, h))
        if scale < 1:
            w, h = max(round(w * scale), 1), max(round(h * scale), 1)
            pixels = cv2.resize(pixels, (w, h), interpolation=cv2.INTER_AREA)
        x, y = (TILE - w) // 2, (TILE - h) // 2
    x += index % SIDE * TILE
    y += index % COUNT // SIDE * TILE
    sheet[y : y + h, x : x + w] = 255 - pixels


def hinted(face, gid, size):
    face.set_pixel_sizes(0, size)
    face.load_glyph(gid, ft.FT_LOAD_NO_AUTOHINT | ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_RENDER)
    g = face.glyph
    b = g.bitmap
    require(b.pitch == b.width and b.pixel_mode == ft.FT_PIXEL_MODE_GRAY, "wrong pixel format")
    raw = ctypes.string_at(b._FT_Bitmap.buffer, b.pitch * b.rows)
    return (
        np.frombuffer(raw, np.uint8).reshape(b.rows, b.width),
        g.bitmap_left,
        round(0.88 * size) - g.bitmap_top,
    )


def check(fonts, root):
    from pan_trace import mask

    started = monotonic()
    cv2.setNumThreads(1)
    require(ft.version() == (2, 13, 2), "expected FreeType 2.13.2")
    roster = read(root / "roster.json")
    rows = roster["rows"]
    compact = roster.get("profile") == "compact"
    pins = COMPACT if compact else PIN
    sizes = [16, 24, 32, 128] if compact else SIZES
    require(
        roster["fonts"] == pins and all(digest(fonts / k) == v for k, v in pins.items()), "wrong source"
    )
    faces = {}
    tests = []
    for px in sizes:
        for w in WEIGHTS:
            matrix = np.fromfile(root / "metrics" / str(px) / f"{w}.bin", np.uint8).reshape(len(rows), 30)
            tests.append((px, w, matrix[:, 26:30]))
            for group in [0, 1]:
                for f, name in enumerate((("acgjm.ttf" if group else "ipamjm.ttf"), *list(pins)[2:])):
                    if (not compact and group and f == 2) or (not f and w != 400):
                        continue
                    face = ft.Face(str(fonts / name), index=group if f else 0)
                    if f:
                        face.set_var_design_coords([w])
                    faces[group, px, w, f] = face
    dest = root / "thumbs"
    dest.mkdir(parents=True, exist_ok=True)
    sheet = np.full((COUNT // SIDE * TILE, SIDE * TILE), 255, np.uint8)
    checksum = hashlib.sha256()
    checked = 0
    for i, (group, d, k, *_) in enumerate(rows):
        for px, w, expected in tests:
            for f, gid in enumerate((d, d, k, k)):
                if not gid or (not compact and group and f == 2) or (not f and w != 400):
                    continue
                face = faces[group, px, w, f]
                render = (
                    hinted(face, gid, px) if compact and f == 3 else mask(face, gid, px, native=compact)
                )
                raw = render[0]
                checksum.update(raw)
                value = counters(raw)
                if expected[i, f] != value:
                    raise ValueError(f"counters {i=} {px=} {w=} {f=} {value=} expected {expected[i, f]}")
                checked += 1
                if px == 24 and w == 400 and f == (0 if d else 2):
                    thumbnail(sheet, i, render)
        if (i + 1) % COUNT == 0 or i + 1 == len(rows):
            require(cv2.imwrite(str(dest / f"{i // COUNT}.png"), sheet), "PNG write")
            sheet.fill(255)
        if (i + 1) % 5000 == 0:
            print(i + 1, checked, round(monotonic() - started, 2), flush=True)
    proof = {"maskDigest": checksum.hexdigest(), "checked": checked, "weights": WEIGHTS, "sizes": sizes}
    store(root / "check.json", proof)
    print(proof, flush=True)
    if (root / "layout.json").exists():
        require(
            read(root / "layout.json")["maskDigest"] == proof["maskDigest"], "native/WASM pixels differ"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("fonts", type=Path)
    p.add_argument("root", type=Path)
    check(**vars(p.parse_args()))
