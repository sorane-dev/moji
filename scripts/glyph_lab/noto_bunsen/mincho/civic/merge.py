"""Rebuild GJ from accepted recipes, then convert the two static faces to OFF5."""

from __future__ import annotations

from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.beyond64k import upper_tables
from noto_parts import check

from ... import static
from ...components import font, gj_archive, records
from ...repertoire import FACES
from .. import build, posts, sources
from . import OFF, SHARED, SIZES, TOTAL, TTC, name, target


def drawing(ft, gid):
    """Compare unpadded outline instructions and both sets of metrics."""
    glyph = ft.getGlyphName(gid)
    kind = "GLYF" if "GLYF" in ft else "glyf"
    outlines = ft[kind]
    return (
        outlines[glyph].compile(outlines),
        *(ft[k if kind == "glyf" else k.upper()][glyph] for k in ("hmtx", "vmtx")),
    )


def replace(gj, args, entries, selected):
    if not selected:
        return
    path = args.upstream / sources.CJK
    with (
        TTFont(path, fontNumber=0, lazy=True) as noto,
        TTFont(args.proof / font.PROOF, lazy=True) as stored,
    ):
        source = gj_archive.catalog(noto, path)
        terminal = posts.terminal(noto)
        palette = gj.getBestCmap()
        for label, row in selected.items():
            e = entries[label]
            glyph = gj_archive.replay(row, e, source, terminal, stored)
            slot = palette[e["inputs"][0][0]]
            check(
                gj.getGlyphID(slot) >= SHARED and e["sample"] == "other",
                "Not a replaceable slot " + label,
            )
            static.replace(gj, slot, glyph)
    gj.recalcBBoxes = True


def collection(args, out, entries, selected, identity):
    with TTCollection(
        args.base / build.FONT, recalcTimestamp=False, recalcBBoxes=False
    ) as faces:
        check(len(faces) == 2, "Expected MJ and GJ only")
        for i, ft in enumerate(faces):
            name(ft, i, identity=identity)
        replace(faces[1], args, entries, selected)
        faces.save(out / TTC)


def shared(mj, gj):
    check(
        list(mj.getGlyphOrder()[:SHARED])
        == list(gj.getGlyphOrder()[:SHARED])
        == [".notdef", "space"],
        "Unexpected common glyph names",
    )
    for gid in range(SHARED):
        check(
            drawing(mj, gid) == drawing(gj, gid),
            "Different outlines or metrics for common slot",
        )
    a, b = mj.getBestCmap(), gj.getBestCmap()
    check(
        (a.keys() & b.keys()) == {0x20, 0xA0}
        and all(a[x] == b[x] == "space" for x in (0x20, 0xA0)),
        "Cross-face conflict",
    )
    check(
        not ({"GSUB", "GPOS", "GDEF", "fvar", "gvar"} & set(gj.keys()))
        and all(t.format in (4, 12) for t in gj["cmap"].tables)
        and gj["maxp"].maxComponentDepth == 0,
        "Unsupported extra GJ tables, substitutions or composites",
    )


def convert(mj, gj, identity):
    shared(mj, gj)
    order = list(mj.getGlyphOrder())
    additional = gj.getGlyphOrder()[SHARED:]
    check(
        len(order) == SIZES[0]
        and len(additional) == SIZES[1] - SHARED
        and not set(order).intersection(additional),
        "Unexpected slot order",
    )
    for slot in additional:
        mj["glyf"][slot] = gj["glyf"][slot]
        for key in ("hmtx", "vmtx"):
            mj[key][slot] = gj[key][slot]
    mj.setGlyphOrder(order + additional)
    for table in mj["cmap"].tables:
        if table.format == 12:
            table.cmap.update(gj.getBestCmap())
    mj["maxp"].numGlyphs = mj["hhea"].numberOfHMetrics = mj["vhea"].numberOfVMetrics = (
        TOTAL
    )
    for attr in ("maxPoints", "maxContours"):
        setattr(mj["maxp"], attr, max(getattr(f["maxp"], attr) for f in (mj, gj)))
    mj["OS/2"].recalcUnicodeRanges(mj)
    mj["OS/2"].recalcAvgCharWidth(mj)
    name(mj, edition="OFF5", identity=identity)
    # All registered UVS refer to the low MJ slots. A format 14 table
    # remains appropriate. GJ entries use full scalar mappings in format 12.
    upper_tables(mj)


def single(out, identity):
    with TTCollection(out / TTC, recalcTimestamp=False, recalcBBoxes=False) as faces:
        convert(faces[0], faces[1], identity)
        faces[0].save(out / OFF)
    records.dump(
        out / "DATA/gid-map.json",
        {
            "input_otc": TTC,
            "output": OFF,
            "num_glyphs": TOTAL,
            "dedup_cross_face": True,
            "face_gid_map": {
                tag: {str(j): target(i, j) for j in range(SIZES[i])}
                for i, tag in enumerate(FACES)
            },
            "dedup_refs": [
                {"face": "GJ", "orig_gid": j, "new_gid": j, "target_gid": j}
                for j in range(SHARED)
            ],
        },
    )
