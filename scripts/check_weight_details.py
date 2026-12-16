#!/usr/bin/env python3
"""Probe the finished MJ faces at the stems, terminals and counters.

The named windows were chosen for the v6 Mincho KAGE baseline. Fail if the
measuring line misses its intended stem. They are not a training set, a
general-purpose terminal detector or a claim about readers' preferences.
No reference font is loaded. Uses the same unhinted FreeType flags as
check_weight_order.py, plus opencv-python-headless for connectivity.
"""

import argparse
import json
import logging
from collections import defaultdict
from ctypes import string_at
from itertools import combinations
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from check_weight_order import FLAGS, STYLES, WEIGHTS, digest, names, require
from fontTools.ttLib import TTFont


def render(face, ch, size):
    face.set_pixel_sizes(0, size)
    gid = face.get_char_index(ord(ch))
    require(gid != 0, "missing " + ch)
    face.load_glyph(gid, FLAGS)
    g = face.glyph
    pix = g.bitmap
    require(
        pix.rows
        and pix.width
        and pix.pitch >= pix.width
        and pix.pixel_mode == ft.FT_PIXEL_MODE_GRAY,
        "need grayscale " + ch,
    )
    v = np.frombuffer(
        string_at(pix._FT_Bitmap.buffer, pix.pitch * pix.rows), np.uint8
    ).reshape(-1, pix.pitch)[:, : pix.width]
    y = round(0.88 * size) - g.bitmap_top
    x = g.bitmap_left
    require(
        0 <= x <= size - pix.width and 0 <= y <= size - pix.rows, "window clips " + ch
    )
    canvas = np.zeros((size, size), np.uint8)
    canvas[y : y + pix.rows, x : x + pix.width] = v
    return canvas


# Centre of a flat horizontal stroke, in 1/200 em. The far right holds
# its uroko. Keep the measuring strip clear of crossing stems.
SCALES = {
    "一": 101,
    "二": 48,
    "三": 38,
    "丁": 35,
    "土": 81,
    "王": 31,
    "木": 62,
    "十": 92,
}
# Centre x of the lower shaft, not the tip. The lower band contains
# the whole leftward return but no other ink within its measuring box.
HOOKS = dict(
    zip(
        "丁寸于水子手才寺永可事刊",
        [101, 134, 100, 99, 99, 101, 113, 133, 99, 152, 98, 172],
        strict=True,
    )
)
DENSE = "口田日目間晶議鬱驚鑑譲薔警齋顔"
SIZE = 800
R = SIZE // 200


def scale(im, center_y):
    top = (center_y - 18) * R
    line = im[top : (center_y + 9) * R, 66 * R : 74 * R]
    black = line >= 128
    width = line.sum(0).mean() / (R * 255)
    require(
        black.any(0).all() and not (black[0].any() or black[-1].any()),
        "missed hairline",
    )
    edge = float(np.median(black.argmax(0)))
    tile = im[top : (center_y + 8) * R, 134 * R :]
    yy, _ = np.where(tile >= 128)
    require(len(yy) > 0 and yy.min() > 0, "serif left the measuring strip")
    above = tile[: int(edge)]
    return {
        "horizontal": width,
        "height": (edge - yy.min()) / R,
        "extraInk": above.sum() / (255 * R**2),
    }


def hook(im, center_x):
    left = (center_x - 48) * R
    region = im[:, left : (center_x + 16) * R]
    span = region[158 * R : 162 * R, 36 * R : 60 * R]
    require(
        (span >= 128).any(1).all() and not (span[:, [0, -1]] >= 128).any(),
        "missed shaft",
    )
    x = 36 * R + int(np.median((span >= 128).argmax(1)))
    tile = region[166 * R :, :x]
    yy, xx = np.where(tile >= 128)
    require(xx.size and xx.min() > 0 and yy.min() > 0, "hook left the measuring strip")
    return {
        "shaft": float(span.sum(1).mean() / (255 * R)),
        "overhang": float((x - xx.min()) / R),
        "extraInk": float(tile.sum() / (255 * R**2)),
    }


def contrast(im):
    # Two cuts of the same cross. Neither passes through the join.
    vertical = im[49 * R : 55 * R, 78 * R : 122 * R]
    horizontal = im[75 * R : 109 * R, 57 * R : 64 * R]
    a = vertical.sum(1).mean() / (255 * R)
    b = horizontal.sum(0).mean() / (255 * R)
    require(2 < b < a < 24, "incorrect cross")
    return {"vertical": a, "horizontal": b, "ratio": a / b}


def counters(im):
    # White is 4-connected. The added exterior has one known label.
    white = np.pad(np.uint8(im < 128), 1, constant_values=1)
    _, lb, stats, _ = cv2.connectedComponentsWithStats(white, connectivity=4)
    interior = stats[1:, cv2.CC_STAT_AREA]
    interior = np.delete(interior, lb[0, 0] - 1)
    require(interior.sum() < im.size, "invalid counters")
    _, cc = cv2.connectedComponents(np.uint8(im >= 128), connectivity=8)
    return {
        "black": int(cc.max()),
        "white": len(interior),
        "innerInkFreeArea": float(interior.sum() / im.size),
        "ink": float(im.mean() / 255),
    }


def summarize(rows):
    return {
        key: float(np.median([q[key] for q in rows.values()]))
        for key in next(iter(rows.values()))
    }


def one(face):
    scales = {c: scale(render(face, c, SIZE), y) for c, y in SCALES.items()}
    hooks = {c: hook(render(face, c, SIZE), x) for c, x in HOOKS.items()}
    results = {
        "cross": contrast(render(face, "十", SIZE)),
        "uroko": scales,
        "hane": hooks,
        "medians": {"uroko": summarize(scales), "hane": summarize(hooks)},
    }
    results["counters"] = {
        s: {c: counters(render(face, c, s)) for c in DENSE} for s in (24, 192, SIZE)
    }
    return results


def pair_set(face):
    selectors = face["cmap"].getcmap(0, 5)
    require(selectors is not None, "need MJ format 14 cmap")
    base = face.getBestCmap()
    groups = defaultdict(dict)
    for selector, entries in sorted(selectors.uvsDict.items()):
        for ch, glyph in entries:
            m = groups[ch]
            m[face.getGlyphID(base[ch])] = "base"
            m.setdefault(face.getGlyphID(glyph or base[ch]), f"U+{selector:X}")
    pairs = {}
    for ch, family in sorted(groups.items()):
        for (a, x), (b, y) in combinations(family.items(), 2):
            require(min(a, b) > 0, ".notdef in pair")
            pairs[f"U+{ch:X}/{x}/{y}"] = (a, b)
    require(pairs, "no variant pairs")
    return pairs


def piece(face, gid):
    face.load_glyph(gid, FLAGS)
    g = face.glyph
    px = g.bitmap
    require(
        px.rows
        and px.width
        and px.pitch >= px.width
        and px.pixel_mode == ft.FT_PIXEL_MODE_GRAY,
        "need grayscale variant",
    )
    pixels = (
        np.frombuffer(string_at(px._FT_Bitmap.buffer, px.pitch * px.rows), np.uint8)
        .reshape(-1, px.pitch)[:, : px.width]
        .copy()
    )
    return g.bitmap_left, -g.bitmap_top, pixels


def pair_score(first, second):
    # Compare in a common pen coordinate system, never by matching
    # the left and top of the *ink*. Retain any out-of-em pixels.
    x, y, a = first
    u, v, b = second
    left = max(x, u)
    top = max(y, v)
    w = max(0, min(x + a.shape[1], u + b.shape[1]) - left)
    h = max(0, min(y + a.shape[0], v + b.shape[0]) - top)
    overlap = 0
    if w and h:
        overlap = int(
            np.minimum(
                a[top - y : top - y + h, left - x : left - x + w],
                b[top - v : top - v + h, left - u : left - u + w],
            ).sum()
        )
    diff = int(a.sum()) + int(b.sum()) - 2 * overlap
    return (diff, diff / (overlap + diff or 1))


def variants(face, pairs, size):
    face.set_pixel_sizes(0, size)
    results = {}
    pieces = {}
    # Keys for each base are grouped. Keep just the current family.
    group = ""
    for label, (a, b) in pairs.items():
        base = label.split("/")[0]
        if base != group:
            pieces.clear()
            group = base
        for i in (a, b):
            if i not in pieces:
                pieces[i] = piece(face, i)
        results[label] = pair_score(pieces[a], pieces[b])
    return results


def transitions(rows):
    out = {}
    for flag, test in (
        ("identical", lambda d, f: d == 0),
        ("underHalfPixel", lambda d, f: d < 128),
        ("underOnePercent", lambda d, f: f < 0.01),
    ):
        masks = [{k for k, v in sample.items() if test(*v)} for sample in rows]
        out[flag] = [
            {
                "count": len(h),
                "new": len(h - masks[1]),
                "recovered": len(masks[1] - h),
                "examples": sorted(h - masks[1])[:8],
            }
            for h in masks
        ]
    return out


def readout(args):
    files = [args.light, args.regular, args.medium]
    family = None
    pairs = None
    faces = []
    measures = []
    for src, weight, style in zip(files, WEIGHTS, STYLES, strict=True):
        with TTFont(src) as face:
            f = (
                names(face, weight, style, False),
                digest(face.reader["cmap"]),
                face["head"].unitsPerEm,
            )
            current = pair_set(face)
            if family is None:
                family = f
                pairs = current
            require(family == f and pairs == current, "inconsistent family")
        ft_face = ft.Face(str(src))
        faces.append(ft_face)
        obs = one(ft_face)
        measures.append(obs)
        print(style, obs["cross"]["ratio"], obs["medians"], flush=True)
    report = {
        "format": 1,
        "weights": list(WEIGHTS),
        "sha256": [digest(p.read_bytes()) for p in files],
        "freetype": ft.version(),
        "ppem": SIZE,
        "em": 200,
        "probes": measures,
        "ivs": {"pairs": len(pairs), "sizes": {}},
    }
    for size in (16, 24, 128):
        record = transitions([variants(face, pairs, size) for face in faces])
        report["ivs"]["sizes"][size] = record
        print(
            "pairs",
            len(pairs),
            size,
            {k: [v["count"] for v in vs] for k, vs in record.items()},
            flush=True,
        )
    return report


if __name__ == "__main__":
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("light", "regular", "medium", "out"):
        p.add_argument(key, type=Path)
    args = p.parse_args()
    cv2.setNumThreads(1)
    result = readout(args)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as f:
        json.dump(result, f, ensure_ascii=False, indent=1, allow_nan=False)
        f.write("\n")
