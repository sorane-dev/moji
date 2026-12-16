#!/usr/bin/env python3
"""Check a static family, including every glyph in each actual MJ/GJ volume.

Requires freetype-py, fonttools and numpy. Analyze one format/volume at
a time (Light Regular Medium). No bitmap is stored. Reject a substitution
of an unrelated family even if the glyph counts happen to match.
"""

import argparse
import json
import logging
from ctypes import string_at
from hashlib import sha256
from pathlib import Path

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont


def require(ok, why):
    if not ok:
        raise ValueError(why)


WEIGHTS = (300, 400, 500)
STYLES = ("Light", "Regular", "Medium")
FLAGS = (
    ft.FT_LOAD_RENDER
    | ft.FT_LOAD_NO_HINTING
    | ft.FT_LOAD_NO_AUTOHINT
    | ft.FT_LOAD_NO_BITMAP
)


def digest(data):
    return sha256(data).hexdigest()


def names(font, weight, style, legacy):
    head = font["head"]
    os2 = font["OS/2"]
    require(
        os2.usWeightClass == weight and head.macStyle & 3 == 0,
        "wrong static weight or style",
    )
    data = font["name"]

    def read(i, lang):
        record = data.getName(i, 3, 1, lang)
        return record.toUnicode() if record else None

    families = []
    for lang in (0x409, 0x411):
        one, two, full, group, variant = (read(i, lang) for i in [1, 2, 4, 16, 17])
        require(all([one, two, full]), "missing localized names")
        require((variant or two) == style, "missing weight label")
        family = group or one
        if not legacy and weight != 400:
            require(
                one == full and two == "Regular" and group and variant == style,
                "bad legacy style group",
            )
        require(full == family + " " + style, "unexpected full name")
        families.append(family)
    return families


def coverage(font):
    order = font.getGlyphOrder()
    sizes = {
        k: [font[k].metrics[name][0] for name in order]
        for k in ("hmtx", "vmtx")
        if k in font
    }
    return {
        "glyphs": len(order),
        "order": digest("\0".join(order).encode()),
        "cmap": digest(font.reader["cmap"]),
        "advance": digest(json.dumps(sizes, sort_keys=True).encode()),
        "units": font["head"].unitsPerEm,
        "format": "cff" if "CFF " in font else "ttf",
    }


def draw(face, gid):
    face.load_glyph(gid, FLAGS)
    bmp = face.glyph.bitmap
    if not bmp.rows or not bmp.width:
        return 0
    require(
        bmp.pitch >= bmp.width and bmp.pixel_mode == ft.FT_PIXEL_MODE_GRAY,
        "need grayscale bitmap",
    )
    a = np.frombuffer(string_at(bmp._FT_Bitmap.buffer, bmp.pitch * bmp.rows), np.uint8)
    return int(a.reshape(-1, bmp.pitch)[:, : bmp.width].sum())


def assess(labels, faces, size):
    for f in faces:
        f.set_pixel_sizes(0, size)
    ink = np.zeros((len(labels) - 1, 3), dtype=np.int64)
    for i in range(1, len(labels)):
        ink[i - 1] = [draw(f, i) for f in faces]
    active = ink.max(axis=1) > 0
    margin = np.diff(ink, axis=1).min(axis=1)
    outliers = [
        {"gid": int(i + 1), "name": labels[i + 1], "ink": ink[i].tolist()}
        for i in np.flatnonzero(active & (margin <= 0))
    ]
    return {
        "ppem": size,
        "tested": int(active.sum()),
        "empty": int((~active).sum()),
        "weightLoss": int(((ink.min(axis=1) == 0) & active).sum()),
        "ordered": int((margin > 0).sum()),
        "equal": int(((margin == 0) & active).sum()),
        "reversed": int((margin < 0).sum()),
        "totalInk": ink.sum(0).tolist(),
        "outliers": outliers,
    }


def inspect(options):
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    files = [options.light, options.regular, options.medium]
    details = []
    labels = []
    ps = []
    for path, weight, style in zip(files, WEIGHTS, STYLES, strict=True):
        with TTFont(path) as face:
            labels = face.getGlyphOrder()
            ps.append(face["name"].getDebugName(6))
            details.append(
                {**coverage(face), "family": names(face, weight, style, options.legacy)}
            )
    require(None not in ps and len(set(ps)) == 3, "invalid PostScript names")
    require(
        details[0] == details[1] == details[2],
        "different encoding, metrics or families",
    )
    handles = [ft.Face(str(path)) for path in files]
    require(
        all(f.num_glyphs == len(labels) for f in handles), "different FreeType count"
    )
    data = {
        "format": 1,
        "sha256": [digest(f.read_bytes()) for f in files],
        "metadata": details[0],
        "postscript": ps,
        "freetype": ft.version(),
        "checks": [],
    }
    for side in options.sizes:
        require(8 <= side <= 1024, "invalid proof size")
        result = assess(labels, handles, side)
        data["checks"].append(result)
        print(
            side,
            ps[1],
            {k: v for k, v in result.items() if k not in {"outliers", "totalInk"}},
            flush=True,
        )
    options.out.parent.mkdir(exist_ok=True, parents=True)
    with options.out.open("x") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    if options.verify:
        require(
            not any(
                v["weightLoss"] or v["reversed"] or v["equal"] for v in data["checks"]
            ),
            "weight tie, reversal or loss",
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("light", "regular", "medium", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--sizes", type=int, nargs="+", default=[24, 192, 512])
    p.add_argument(
        "--verify",
        action="store_true",
        help="require strictly increasing ink for every nonempty glyph at every size",
    )
    p.add_argument(
        "--legacy", action="store_true", help="also read earlier pre-style-link builds"
    )
    inspect(p.parse_args())
