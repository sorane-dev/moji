"""Rebuild the left 食 radical without changing a fitted right half.

The upper stroke and the pair of horizontal strokes below 日 together
identify the MJ form. The third combination (一 with a rising terminal)
is already in the drawings and is deliberately not substituted.
"""

from __future__ import annotations

from noto_parts import check, rings

from ..geometry import verify_geometry
from ..static import assembled
from .crowns import adjust, contours, set_contours

SOURCES = {
    "飯": ("cid44246", (2, 3, 4)),
    "餌": ("cid44317", (4, 5, 6, 7)),
    "饌": ("cid44494", (8, 9, 10, 11)),
}


def templates(noto):
    drawings = {}
    for letter, (cid, indices) in SOURCES.items():
        check(noto.getBestCmap()[ord(letter)] == cid, "Unexpected food radical donor")
        paths = rings(noto.getGlyphSet()[cid])
        glyph = assembled([paths[i] for i in indices])
        glyph.recalcBounds(None)
        drawings[letter] = glyph
    return drawings


def change(glyph, donor, remove, left, right):
    paths = list(contours(glyph))
    check(
        3 <= len(set(remove)) == len(remove) <= 5
        and min(remove) >= 0
        and max(remove) < len(paths),
        "Unexpected food radical",
    )
    check(0 <= left < 253 and 1250 < right - left < 2100, "Invalid 食 width")
    original = [p for i, p in enumerate(paths) if i not in remove]
    width = donor.xMax - donor.xMin
    for path in contours(donor):
        original.append(
            [
                ((left + round((x - donor.xMin) * (right - left) / width), y), flag)
                for (x, y), flag in path
            ]
        )
    result = set_contours(glyph, original)
    verify_geometry(result)
    return result


def apply(plan, rows, noto):
    drawings = templates(noto)

    def transform(row, key, glyph):
        letter = row["donor"]
        remove = list(map(int, row["remove"].split(",")))
        h = change(glyph, drawings[letter], remove, int(row["left"]), int(row["right"]))
        form = (
            "上を縦画、下を払う" if letter == "飯" else "上を横画、下を横画二本にする"
        )
        return h, f"食偏の{form}、{letter} JP {SOURCES[letter][0]}"

    return adjust(plan, rows, transform)
