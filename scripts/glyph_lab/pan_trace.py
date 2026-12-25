"""High-resolution raster input for large variable families.

The only information read here from the reference character is its bitmap
and origin. A PBM pipe keeps the offline tracing program out of the font.
"""

from __future__ import annotations

import argparse
import ctypes
import io
import json
import os
import subprocess
from pathlib import Path
from time import monotonic
from xml.etree import ElementTree

import freetype as ft
import numpy as np
from motion_data import curves
from motion_geometry import UPEM, ContourSet
from outline import set_origin
from outline_health import valid
from prepare import ROOT, render

TRACER = ROOT / "target/release/examples/glyph_probe"


def mask(face, gid, size, *, native=False):
    if native:
        face.set_transform(ft.Matrix(65536, 0, 0, 65536), ft.Vector(0, 0))
    else:
        set_origin(face, size)
    face.set_pixel_sizes(0, size)
    face.load_glyph(gid, ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_RENDER)
    glyph = face.glyph
    b = glyph.bitmap
    if not b.width or not b.rows or b.pitch != b.width or b.pixel_mode != ft.FT_PIXEL_MODE_GRAY:
        raise ValueError("empty or unsupported bitmap")
    raw = ctypes.string_at(b._FT_Bitmap.buffer, b.pitch * b.rows)
    pixels = np.frombuffer(raw, np.uint8).reshape(b.rows, b.width)
    # Use the ideographic typographic ascender even for fonts with tall
    # horizontal line metrics. The native grid only changes the sampling.
    ascent = face.ascender / face.units_per_EM
    offset = round(ascent * size) if native and abs(ascent - 0.88) < 0.001 else round(0.88 * size)
    return pixels, glyph.bitmap_left, offset - glyph.bitmap_top


def trace_bitmap(pixels, x, y, size, *, alpha=0.6, tolerance=0.15, cut=128):
    h, w = pixels.shape
    packed = np.packbits(pixels >= cut, axis=1)
    if not packed.any():
        raise ValueError("empty image")
    raw = subprocess.run(
        [os.getenv("POTRACE", "potrace"), "-s", "-t", "0", "-a", str(alpha), "-O", str(tolerance)],
        input=f"P4\n{w} {h}\n".encode() + packed.tobytes(),
        capture_output=True,
        check=True,
    )
    group = ElementTree.fromstring(raw.stdout).find("{*}g")
    if (
        group is None
        or group.get("transform") != f"translate(0.000000,{h}.000000) scale(0.100000,-0.100000)"
    ):
        raise ValueError("unexpected transform")
    # Potrace emits absolute M followed by relative coordinates. Translate
    # each new subpath, retaining fractional vertices and deliberate overshoot.
    import re

    dx = x * 10
    dy = (size - h - y) * 10

    def start(m):
        return f"M{int(m[1]) + dx} {int(m[2]) + dy} "

    paths = []
    for element in group.findall("{*}path"):
        path = element.attrib["d"]
        if not path.startswith("M") or re.search("[A-LN-Y]", path):
            raise ValueError("unexpected absolute curve")
        paths.append(re.sub(r"M\s*(-?\d+)\s+(-?\d+)\s*", start, path))
    if not paths:
        raise ValueError("missing paths")
    return " ".join(paths)


def photo(face, gid, size, *, native=False, **opts):
    return trace_bitmap(*mask(face, gid, size, native=native), size, **opts)


def compile_faces(paths, side):
    raw = subprocess.check_output(
        [TRACER, "--no-simplify", "--upem", str(UPEM)],
        input=json.dumps(dict(side=side, paths=paths)).encode(),
    )
    face = ft.Face(io.BytesIO(raw))
    gids = [face.get_char_index(0xF0000 + i) for i in range(len(paths))]
    if not all(gids) or len(set(gids)) != len(gids):
        raise ValueError("lost outline")
    return face, gids


def compare(a, i, b, j, size):
    set_origin(a, size)
    set_origin(b, size)
    A = render(a, i, size, []).astype(np.int16)
    B = render(b, j, size, []).astype(np.int16)
    p, q = A >= 128, B >= 128
    return (
        float((p & q).sum() / max(1, (p | q).sum())),
        float(np.minimum(A, B).sum() / max(1, np.maximum(A, B).sum())),
    )


def trial(src, ids, size, alpha, tolerance):
    start = monotonic()
    paths = [photo(src, gid, size, alpha=alpha, tolerance=tolerance) for gid in ids]
    dest, new = compile_faces(paths, size)
    elapsed = monotonic() - start
    row = []
    for i, j in zip(ids, new, strict=True):
        item = ContourSet.read(curves(dest, j))
        clean = valid(item.health(item.base, 48))
        row.append(
            [
                i,
                len(item.base),
                int(clean),
                *[x for s in (24, 128, 512) for x in compare(src, i, dest, j, s)],
            ]
        )
    means = np.mean(row, axis=0)
    print(
        size,
        alpha,
        tolerance,
        len(ids),
        round(elapsed, 2),
        "s",
        np.round(means[1:], 6).tolist(),
        flush=True,
    )
    return dict(size=size, alpha=alpha, tolerance=tolerance, elapsed=elapsed, results=row)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("font", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--n", type=int, default=128)
    p.add_argument("--first", type=int, default=2)
    p.add_argument("--face", type=int, default=0)
    p.add_argument("--sizes", type=int, nargs="+", default=[1024, 1536, 2048, 3072, 4096])
    a = p.parse_args()
    source = ft.Face(str(a.font), index=a.face)
    gids = (
        np.random.default_rng(482801)
        .choice(np.arange(a.first, source.num_glyphs), a.n, replace=False)
        .tolist()
    )
    all_rows = []
    for s in a.sizes:
        for alpha, opt in [(0.6, 0.15), (0.95, 0.44)]:
            all_rows.append(trial(source, gids, s, alpha, opt))
            a.out.write_text(json.dumps(all_rows))
