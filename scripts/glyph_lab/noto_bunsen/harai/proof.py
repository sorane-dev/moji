"""Append only changed drawings. Reuse a sheet cell across all MJ aliases."""

from __future__ import annotations

import json
from collections import defaultdict
from contextlib import ExitStack

from fontTools.ttLib import TTFont
from noto_parts import check

from ..plates import path, save
from ..repertoire import mapping
from ..static import EM, ORIGIN
from . import VERSION, parts
from .build import FILENAME
from .curves import points

PICKS = (
    "GJ000089",
    "MJ021790",
    "GJ000012",
    "GJ002698",
    "MJ034094",
    "GJ000018",
    "GJ001038",
    "MJ046811",
    "GJ000014",
    "MJ043250",
    "GJ002384",
    "GJ001673",
)


def join(index, fonts, changes):
    by_key, references = {}, {}
    ids = defaultdict(list)
    for face, font in fonts.items():
        for key, name in mapping(font).items():
            by_key.setdefault(key, (face, font.getGlyphID(name)))
    for cp, vs, i, *_ in index["rows"]:
        glyph = by_key[(cp, vs) if vs else (cp,)]
        check(references.setdefault(i, glyph) == glyph, "Ambiguous proof alias")
    for i, glyph in references.items():
        if glyph in changes:
            ids[glyph].append(i)
    check(ids.keys() == changes.keys(), "Missing edited glyphs in study index")
    priority = {label: i for i, label in enumerate(PICKS)}

    def order(i):
        label = index["proofs"][i][0]
        return priority.get(label, len(PICKS)), label, i

    for aliases in ids.values():
        aliases.sort(key=order)
    keys = sorted(ids, key=lambda k: order(ids[k][0]))
    first = tuple(index["proofs"][ids[k][0]][0] for k in keys[: len(PICKS)])
    check(first == PICKS, "Unexpected opening specimens")
    return [(k, ids[k]) for k in keys]


def marks(change, glyph):
    tips = [list(map(int, xy.split(","))) for xy in change["tips"].split()]
    # The radical replaces a whole contour. Mark its left terminal, not
    # the bottom end of the upright or an unrelated sweep to its right.
    if change["gj"] in parts.recipes():
        i = int(parts.recipes()[change["gj"]]["ring"])
        z = min((p for p, on in points(glyph, i) if on), key=lambda p: p.real)
        tips.append([round(z.real), round(z.imag)])
    check(tips, "A sweep specimen needs a mark")
    return tips


def write_revision(file, paths):
    """One changed Regular outline per row, sharing the original 4096-unit grid."""
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="128" height="{128 * len(paths)}" viewBox="0 0 {EM} {EM * len(paths)}">'
    ]
    for j, d in enumerate(paths):
        lines.append(
            f'<g id="r{j}" transform="translate(0 {j * EM})">'
            f'<path transform="translate(0 {ORIGIN}) scale(1 -1)" d="{d}"/></g>'
        )
    file.write_text("\n".join([*lines, "</svg>", ""]), encoding="utf8")


def append_sheets(out, sheets, changes):
    index = json.loads((sheets / "index.json").read_text(encoding="utf8"))
    check(index["version"] == "0.004", "Missing 0.004 index")
    size = index["size"]
    edits = []
    with ExitStack() as stack:
        fonts = {
            face: stack.enter_context(TTFont(out / FILENAME, fontNumber=i, lazy=True))
            for i, face in enumerate(("MJ", "GJ"))
        }
        for f in fonts.values():
            check(
                f["hhea"].ascent == ORIGIN and f["head"].unitsPerEm == EM,
                "Grid mismatch",
            )
        sources = {k: (f.getGlyphSet(), f["glyf"]) for k, f in fonts.items()}
        items = join(index, fonts, changes)
        for start in range(0, len(items), size):
            rows = items[start : start + size]
            paths = []
            for key, aliases in rows:
                face, gid = key
                name = fonts[face].getGlyphName(gid)
                d, width = path(*sources[face], name)
                check(width == EM and d.startswith("M"), "Unexpected trial cell")
                entry = changes[key]
                tips = marks(entry, sources[face][1][name])
                edits.append([aliases, tips, *entry["parts"].split()])
                paths.append(d)
            write_revision(sheets / f"h{start // size}.svg", paths)
    index.update(haraiVersion=VERSION, harai=edits)
    save(sheets, "index.json", index)
    print(len(edits), "sweep specimens", flush=True)
