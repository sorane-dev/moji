"""Trace coverage masks, compile a temporary CFF font and read its cmap back."""

import io
import json
import os
import subprocess
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from xml.etree import ElementTree

import freetype as ft
import numpy as np
from prepare import ROOT, render
from scipy import ndimage as ndi


def trace(image, factor, options=()):
    if factor != 1:
        image = ndi.zoom(image, factor, order=3, grid_mode=True, mode="nearest")
    n = len(image)
    pgm = f"P5\n{n} {n}\n255\n".encode() + (255 - image).tobytes()
    result = subprocess.run(
        [os.getenv("POTRACE", "potrace"), "-s", "-t", "0", "-k", "0.5", *options],
        input=pgm,
        capture_output=True,
        check=True,
    )
    svg = ElementTree.fromstring(result.stdout)
    expected = f"translate(0.000000,{n}.000000) scale(0.100000,-0.100000)"
    group = svg.find("{*}g")
    if group is None or group.get("transform") != expected:
        raise ValueError("unexpected Potrace SVG coordinates")
    return " ".join(path.attrib["d"] for path in group.findall("{*}path"))


def roundtrip(
    images,
    sizes=(128,),
    factor=2,
    workers=6,
    fractional=False,
    *,
    trace_args=(),
    font_args=(),
    font_output=None,
):
    """Compile and read back the OTF. Only write an explicitly requested local specimen."""
    if len(images.shape) != 3 or images.shape[1] != images.shape[2] or factor < 1:
        raise ValueError("expected square masks and positive magnification")
    with ProcessPoolExecutor(max_workers=workers) as pool:
        paths = list(
            pool.map(
                partial(trace, factor=factor, options=trace_args), images, chunksize=8
            )
        )
    return compile_otf(
        {"paths": paths, "side": images.shape[1] * factor},
        sizes,
        fractional,
        font_args=font_args,
        font_output=font_output,
    )


def compile_otf(
    batch,
    sizes,
    fractional=True,
    *,
    font_args=(),
    font_output=None,
    binary=ROOT / "target/release/examples/glyph_lab_otf",
):
    data = subprocess.check_output(
        [binary, *font_args], input=json.dumps(batch).encode()
    )
    face = ft.Face(io.BytesIO(data))
    n = len(batch.get("paths", batch.get("glyphs", batch.get("names"))))
    gids = [face.get_char_index(0xF0000 + i) for i in range(n)]
    if not all(gids) or len(set(gids)) != n:
        raise ValueError("cmap mismatch")
    tiles, overflow = {}, {}
    for s in sizes:
        if fractional:
            set_origin(face, s)
        outside = []
        tiles[s] = np.stack([render(face, g, s, outside) for g in gids])
        overflow[s] = [gids.index(g) + 1 for g in outside]
    if font_output is not None:
        with font_output.open("xb") as f:
            f.write(data)
    return tiles, len(data), overflow


def set_origin(face, s):
    delta = round((round(0.88 * s) - 0.88 * s) * 64)
    face.set_transform(ft.Matrix(65536, 0, 0, 65536), ft.Vector(0, delta))
