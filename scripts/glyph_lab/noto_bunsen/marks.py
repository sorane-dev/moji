"""Fit Noto's hentaigana and their two voicing marks within one full-width cell."""

from __future__ import annotations

import cv2
import numpy as np
import uharfbuzz as hb
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

from bunsen_gothic.gothic_quality import render
from noto_parts import check, shape

from .geometry import tiny_face
from .static import EM, SCALE, replace

# No ccmp ligature in either Noto Hentaigana source for these two combinations.
UNGROUPED = {(0x1B08E, 0x3099): 0x1002AA, (0x1B098, 0x3099): 0x1002AB}
SIZE = 256
MARK_SCALE = 0.74


def draw(glyphs, *placements):
    pen = TTGlyphPen(None)
    for name, scale, x, y in placements:
        path = DecomposingRecordingPen(glyphs)
        glyphs[name].draw(path)
        a = scale * SCALE
        path.replay(TransformPen(pen, (a, 0, 0, a, SCALE * x, SCALE * y)))
    glyph = pen.glyph(dropImpliedOnCurves=True)
    glyph.recalcBounds(None)
    return glyph


def mask(glyphs, placement):
    face = tiny_face([draw(glyphs, placement)])
    return render(face, 1, SIZE) > 16


def fit(src, glyphs, body, mark, base_x, mark_x, scale):
    # Keep the original horizontal anchor when there is room. Many original
    # 1000-unit ligatures extend beyond 1100, so reserve a gutter on the right.
    ms = MARK_SCALE * scale
    m = src["glyf"][mark]
    offset = min(977 - ms * m.xMax, 500 * (1 - scale) + scale * mark_x)
    accent = (mark, ms, offset, 858 - ms * m.yMax)
    distances = cv2.distanceTransform(
        (~mask(glyphs, accent)).astype(np.uint8), cv2.DIST_L2, 5
    )
    for factor in (1, 0.98):
        size = scale * factor
        x = base_x * size + 500 * (1 - size)
        y = 380 * (1 - size)
        limit = round(
            min(98, max(0, x + size * src["glyf"][body].xMin - 22)) * SIZE / 1000
        )
        ink = mask(glyphs, (body, size, x, y))
        ys, xs = np.nonzero(ink & (distances < 52))
        for shift in range(0, limit + 1, 2):
            if len(xs) and distances[ys, xs - shift].min() < 10:
                continue
            base = (body, size, x - shift * 1000 / SIZE, y)
            glyph = draw(glyphs, base, accent)
            check(0 < glyph.xMin and glyph.xMax < EM, "Overhanging kana")
            return glyph, base, accent
    raise ValueError(f"No position with a clear voicing mark for {body}")


def compose(base, target, changes, path, src, scale, weight, kana):
    shaper = hb.Font(hb.Face(path.read_bytes()))
    if base.style == "Serif":
        shaper.set_variations({"wght": weight})
    cmap = src.getBestCmap()
    glyphs = src.getGlyphSet()
    placed = {}
    for seq, cp in base.pairs.items():
        if seq[0] not in kana:
            continue
        body, mark = (cmap[c] for c in seq)
        run = shape(shaper, src.getGlyphOrder(), seq, "ltr")
        if seq in UNGROUPED:
            check(
                UNGROUPED[seq] == cp and [r[0] for r in run] == [body, mark],
                "Unexpected glyph pair",
            )
            origin = body + " + " + mark
            x, mx = 0, 950
        else:
            check(len(run) == 1 and run[0][1] == 1000, "Unrecognized voicing sequence")
            origin = run[0][0]
            a, b = src["glyf"][origin].components
            check(
                (a.glyphName, b.glyphName) == (body, mark) and a.y == b.y == 0,
                "Unknown composite",
            )
            x, mx = a.x, b.x
        glyph, left, right = fit(src, glyphs, body, mark, x, mx, scale)
        dest = target[cp,]
        check(dest not in changes, "Duplicate kana destination")
        replace(base.mj, dest, glyph)
        recipe = " + ".join(
            f"{n} *{s:g} ({dx:g},{dy:g})" for n, s, dx, dy in (left, right)
        )
        changes[dest] = (
            "kana-mark",
            f"Noto{base.style}Hentaigana {origin} wght={weight} / {recipe}",
        )
        placed[cp] = changes[dest]
    check(
        len(placed) == 177 and set(UNGROUPED.values()) <= placed.keys(),
        "Lost marked hentaigana",
    )
    return placed
