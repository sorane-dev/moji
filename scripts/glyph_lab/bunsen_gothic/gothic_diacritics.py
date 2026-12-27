"""Compose missing alphabetic alternates in the IPAex style, including below-em marks."""

from __future__ import annotations

import unicodedata
from functools import lru_cache

import cv2
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

if __package__:
    from .gothic_fit import Result, compile_face
    from .gothic_geometry import Outline
    from .gothic_letters import supplements
    from .gothic_quality import render, soft_iou
    from .gothic_sources import Sources
else:
    from gothic_fit import Result, compile_face
    from gothic_geometry import Outline
    from gothic_letters import supplements
    from gothic_quality import render, soft_iou
    from gothic_sources import Sources


ABOVE = {
    0x301: "´",
    0x302: "ˆ",
    0x303: "˜",
    0x306: "˘",
    0x307: "˙",
    0x308: "¨",
    0x30C: "ˇ",
}


def boxes(glyph):
    start = 0
    for end in glyph.endPtsOfContours:
        x, y = zip(*glyph.coordinates[start : end + 1])
        yield min(x), min(y), max(x), max(y)
        start = end + 1


def compose(source, teacher, name, base, diacritic):
    """Keep the inherited advance and use the same IPAex stem as the plain letter."""
    cmap = teacher.getBestCmap()
    original = source["glyf"][name]
    letter = cmap[ord(base)]
    body = teacher["glyf"][letter]
    width = source["hmtx"][name][0]
    dx = round((width - teacher["hmtx"][letter][0]) / 2)
    pen = TTGlyphPen(None)
    body.draw(TransformPen(pen, (1, 0, 0, 1, dx, 0)), None)
    if diacritic == 0x327:
        # In this source these are Latvian comma-below shapes, not attached cedillas.
        below = [p for p in boxes(original) if p[3] < 0]
        if len(below) != 1:
            return None
        left, bottom, right, top = below[0]
        mark = teacher["glyf"][cmap[ord(",")]]
        sx = sy = (top - bottom) / (mark.yMax - mark.yMin)
        x = (left + right - sx * (mark.xMin + mark.xMax)) / 2
        y = top - sy * mark.yMax
    elif diacritic == 0x328:
        mark = teacher["glyf"][cmap[ord("˛")]]
        # The top edge of the ogonek must join the bottom of the stem or bowl.
        attach = {"I": 294, "i": 276, "U": 842, "u": 966}
        if base not in attach:
            return None
        top = [p[0] for p in mark.coordinates if p[1] == mark.yMax]
        sx = sy = 1.0 if base.isupper() else 0.86
        x = dx + attach[base] - sx * (min(top) + max(top)) / 2
        y = body.yMin + 48 - sy * mark.yMax
    else:
        if base == "i":
            return None
        mark = teacher["glyf"][cmap[ord(ABOVE[diacritic])]]
        parts = sorted(boxes(original), key=lambda a: -a[1])[: mark.numberOfContours]
        if len(parts) != mark.numberOfContours:
            return None
        l, b, r, t = (
            min(a[0] for a in parts),
            min(a[1] for a in parts),
            max(a[2] for a in parts),
            max(a[3] for a in parts),
        )
        sx = sy = min(1.12, max(0.83, (t - b) / (mark.yMax - mark.yMin)))
        if 0x391 <= ord(base) <= 0x3C9 and diacritic == 0x301:
            sx, sy = 0.82, 1.4
        x = (l + r - sx * (mark.xMin + mark.xMax)) / 2
        y = (b + t - sy * (mark.yMin + mark.yMax)) / 2
    mark.draw(TransformPen(pen, (sx, 0, 0, sy, x, y)), None)
    glyph = pen.glyph()
    glyph.recalcBounds(None)
    if diacritic == 0x328:
        import pathops
        from fontTools.ttLib.removeOverlaps import ttfGlyphFromSkPath

        path = pathops.Path()
        glyph.draw(path.getPen(), None)
        glyph = ttfGlyphFromSkPath(pathops.simplify(path, clockwise=True))
        glyph.recalcBounds(None)
        if glyph.numberOfContours != body.numberOfContours:
            return None
    if Outline(glyph).hits() != 0 or glyph.xMin < -48 or glyph.xMax > width + 48:
        return None
    rendered = compile_face([glyph])
    mask = render(rendered, 1, pad=96)
    baseline = 96 + 226
    # Explicitly check the untrimmed body and lower mark. A 256px crop alone hides this failure.
    if diacritic in (0x327, 0x328):
        if cv2.countNonZero(mask[baseline + 32 :]) < 32:
            return None
        expected = TTGlyphPen(None)
        body.draw(TransformPen(expected, (1, 0, 0, 1, dx, 0)), None)
        body_mask = render(compile_face([expected.glyph()]), 1, pad=96)
        if soft_iou(mask[: baseline - 12], body_mask[: baseline - 12]) < 0.999:
            return None
    return Result(
        glyph,
        render(rendered, 1),
        1.0,
        {"image": "composed", "base": base, "mark": diacritic},
    )


@lru_cache(maxsize=1)
def alphabet(proto):
    src = Sources(proto)
    found = {}
    with TTFont(src.mj) as mj, TTFont(src.ipa("g")) as ipa:
        available = ipa.getBestCmap()
        for cp, name in mj.getBestCmap().items():
            if not 0x100 <= cp < 0x500 or cp in available or not name.startswith("aj"):
                continue
            text = unicodedata.normalize("NFD", chr(cp))
            if len(text) != 2 or ord(text[0]) not in available or not text[0].isalpha():
                continue
            accent = ord(text[1])
            if accent not in ABOVE and accent not in (0x327, 0x328):
                continue
            result = compose(mj, ipa, name, text[0], accent)
            if result:
                result.params["cp"] = cp
                found[mj.getGlyphID(name)] = result
        encoded = mj.getBestCmap()
        for ch, drawing in supplements(ipa):
            cp = ord(ch)
            if cp in available or cp not in encoded:
                continue
            name = encoded[cp]
            gid = mj.getGlyphID(name)
            if not name.startswith("aj") or gid in found:
                raise ValueError(f"Ambiguous supplement {ch}")
            glyph = drawing.finish()
            glyph.recalcBounds(None)
            if (
                Outline(glyph).hits()
                or glyph.xMin < 0
                or glyph.xMax > mj["hmtx"][name][0]
            ):
                raise ValueError(f"Overlap or overhang in {ch}")
            face = compile_face([glyph])
            if cv2.countNonZero(render(face, 1, pad=96)) < 20:
                raise ValueError(f"Missing supplement {ch}")
            found[gid] = Result(
                glyph, render(face, 1), 1.0, {"image": "components", "cp": cp}
            )
    return found
