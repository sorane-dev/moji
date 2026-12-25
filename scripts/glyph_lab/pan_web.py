"""Local proof resources.

Use the actual CFF2 programs unchanged. Isolate viewer-only slot addresses
(plane 15) from the desktop fonts' public Unicode and IVS mappings. The
original release face still uses its own subroutine and variation stores.
"""

import argparse
import logging
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from time import monotonic

import freetype as ft
from fit_integrity import signature
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString
from fontTools.ttLib import TTFont, woff2
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from motion_font import REGIONS
from motion_geometry import ASCENT, UPEM
from pan_font import DATE, prefix
from pan_plan import GROUPS, SIZES, digest, reach, read, sources, store

SPAN = 512
OFFSET = 0xF0000


@contextmanager
def compress_fast():
    # Only in this isolated command. Compression level has no effect on
    # decompression or the font tables, but saves hours for a CJK family.
    original = woff2.brotli.compress

    def fast(data, mode):
        return original(data, mode=mode, quality=5)

    woff2.brotli.compress = fast
    try:
        yield
    finally:
        woff2.brotli.compress = original


def face_bytes(file):
    buf = BytesIO()
    woff2.decompress(file, buf)
    buf.seek(0)
    return ft.Face(buf)


def save(font, file):
    tmp = file.with_suffix(".new")
    font.recalcBBoxes = False
    font.recalcTimestamp = False
    font.flavor = "woff2"
    with compress_fast():
        font.save(tmp, reorderTables=False)
    tmp.replace(file)


def directory(root):
    return root / "serve/fit-gap/weights"


def reference(root, style, group):
    src = sources(root)[style]
    index = GROUPS.index(group)
    place = directory(root) / "prior"
    place.mkdir(exist_ok=True, parents=True)
    file = place / f"{style}-{group}.woff2"
    source = src.with_name(src.stem + "-VF.otc")
    with TTFont(source, fontNumber=index, lazy=True, recalcTimestamp=False) as f:
        count = SIZES[index]
        if count != f["maxp"].numGlyphs:
            raise ValueError("wrong release")
        names = f.getGlyphOrder()
        t = CmapSubtable.newSubtable(12)
        t.platformID = 3
        t.platEncID = 10
        t.language = 0
        t.cmap = {OFFSET + i: gid for i, gid in enumerate(names) if i}
        f["cmap"].tables = [t]
        title = f"Study comparator {style} {group}"
        for key, new in (
            (1, title),
            (3, title + " 0.900"),
            (4, title + " Regular"),
            (6, title.replace(" ", "") + "-Regular"),
            (16, title),
            (25, title.replace(" ", "")),
        ):
            for record in list(f["name"].names):
                if record.nameID == key:
                    f["name"].setName(new, key, record.platformID, record.platEncID, record.langID)
        save(f, file)
    with TTFont(file, lazy=True) as out:
        mapping = out.getBestCmap()
        if len(mapping) != count - 1 or any(
            out.getGlyphID(mapping[OFFSET + i]) != i for i in range(1, count)
        ):
            raise ValueError("remapped reference incorrectly")
    actual = face_bytes(file)
    old = ft.Face(str(source), index=index)
    for w in (300, 400, 700):
        actual.set_var_design_coords([w])
        old.set_var_design_coords([w])
        for gid in range(2, count, 73):
            if actual.get_char_index(OFFSET + gid) != gid:
                raise ValueError("bad lookup")
            if not old.load_glyph(gid, ft.FT_LOAD_NO_SCALE) and old.glyph.outline.n_points:
                if signature(actual, gid) != signature(old, gid):
                    raise ValueError("changed release")
    store(
        file.with_suffix(".json"),
        dict(
            font=file.name,
            bytes=file.stat().st_size,
            sha=digest(file),
            original=digest(source),
            style=style,
            group=group,
            count=count,
        ),
    )
    print("comparison", style, group, count, file.stat().st_size, flush=True)


def tile(font, src, start, end, out, face, empty):
    names = font.getGlyphOrder()
    subset = [names[0]] + names[max(1, start) : end]
    h = font["hmtx"].metrics
    b = FontBuilder(UPEM, isTTF=False)
    b.setupGlyphOrder(subset)
    mapping = {OFFSET + gid: names[gid] for gid in range(max(1, start), end)}
    b.setupCharacterMap(mapping)
    b.setupHorizontalMetrics({s: h[s] for s in subset})
    b.setupHorizontalHeader(ascent=ASCENT, descent=ASCENT - UPEM, lineGap=0)
    b.setupOS2(
        sTypoAscender=ASCENT,
        sTypoDescender=ASCENT - UPEM,
        usWinAscent=font["OS/2"].usWinAscent,
        usWinDescent=font["OS/2"].usWinDescent,
    )
    b.setupPost(keepGlyphNames=False)
    variable = "CFF2" in font
    table = "CFF2" if variable else "CFF "
    for tag in ("name", "fvar", "STAT") if variable else ("name",):
        b.font[tag] = font[tag]
    chars = {n: T2CharString(bytecode=src[n].bytecode) for n in subset}
    if not all(g.bytecode is not None for g in chars.values()):
        raise ValueError("reencoded program")
    if variable:
        b.setupCFF2(chars, regions=REGIONS)
    else:
        from pan_font import cid

        box = [getattr(font["head"], key) for key in ("xMin", "yMin", "xMax", "yMax")]
        cid(
            b,
            font["name"].getDebugName(6).removesuffix("-Regular"),
            font["name"].getDebugName(1),
            chars,
            box,
        )
    b.setupMaxp()
    head = b.font["head"]
    for attr in ("xMin", "xMax", "yMin", "yMax", "fontRevision"):
        setattr(head, attr, getattr(font["head"], attr))
    head.flags &= ~2
    head.created = head.modified = DATE
    save(b.font, out)
    # Compare raw programs as well as instantiated outlines at a few
    # positions. Include a non-master position to catch a region error.
    with TTFont(out, lazy=True) as check:
        code = check[table].cff.topDictIndex[0].CharStrings
        for gid in range(max(1, start), end):
            name = check.getBestCmap()[gid + OFFSET]
            if code[name].bytecode != src[names[gid]].bytecode:
                raise ValueError("altered charstring")
    f = face_bytes(out)
    for weight in (300, 400, 571, 700) if variable else (400,):
        if variable:
            face.set_var_design_coords([weight])
            f.set_var_design_coords([weight])
        for gid in range(max(1, start), end):
            index = f.get_char_index(OFFSET + gid)
            if not index:
                raise ValueError("missing glyph")
            if gid in empty:
                f.load_glyph(index, ft.FT_LOAD_NO_SCALE)
                if f.glyph.outline.n_points:
                    raise ValueError("space changed")
            elif signature(f, index) != signature(face, gid):
                raise ValueError(f"changed instance {out.name} {gid} {weight}")


def export(root, style, group, sample, desktop, regular=False):
    start = monotonic()
    table_tag = "CFF " if regular else "CFF2"
    source = (
        root
        / "pan"
        / style
        / ("smoke" if sample else "fonts")
        / (prefix(style, group) + (".otf" if regular else "-VF.otf"))
    )
    info = read(source.with_suffix(".json"))
    if digest(source) != info["sha"] or info["sample"] != sample:
        raise ValueError("stale source")
    folder = directory(root) / ("sample" if sample else "fonts") / (source.stem + "-" + info["sha"][:12])
    folder.mkdir(exist_ok=True, parents=True)
    face = ft.Face(str(source))
    table = read(root / f"pan/plan-{group}.json")
    empty = {
        x["gid"]
        for x in table["rows"]
        if x["source"] == "space" or (x["source"] == "mj" and not x["audit"])
    }
    if group == "GJ":
        empty.add(1)
    stamps = {}
    with TTFont(source, lazy=True, recalcTimestamp=False) as font:
        top = font[table_tag].cff.topDictIndex[0]
        if len(font[table_tag].cff.GlobalSubrs) or hasattr(top.FDArray[0].Private, "Subrs"):
            raise ValueError("unexpected subroutines")
        for i in range(0, info["count"], SPAN):
            out = folder / f"{i // SPAN}.woff2"
            end = min(info["count"], i + SPAN)
            tile(font, top.CharStrings, i, end, out, face, empty)
            stamps[out.name] = digest(out)
            if i % 4096 == 0:
                print(style, group, i, end, round(monotonic() - start, 1), flush=True)
    dest = source.with_suffix(".woff2")
    if desktop:
        with TTFont(source, lazy=True, recalcTimestamp=False) as font:
            save(font, dest)
        with TTFont(dest, lazy=True) as web, TTFont(source, lazy=True) as otf:
            if reach(web) != reach(otf) or web.getTableData(table_tag) != otf.getTableData(table_tag):
                raise ValueError("invalid full webfont")
    doc = dict(
        folder=folder.name,
        source=info["sha"],
        span=SPAN,
        count=info["count"],
        desktop=digest(dest) if desktop else None,
        tiles=stamps,
        bytes=sum((folder / k).stat().st_size for k in stamps),
    )
    store(folder / "manifest.json", doc)
    store(source.with_suffix(".web.json"), doc)
    print(
        "verified",
        style,
        group,
        info["count"],
        len(stamps),
        doc["bytes"],
        round(monotonic() - start, 1),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=("Mincho", "Gothic"))
    p.add_argument("group", choices=GROUPS)
    p.add_argument("--comparison", action="store_true")
    p.add_argument("--regular", action="store_true")
    p.add_argument("--sample", action="store_true")
    p.add_argument("--desktop", action="store_true")
    a = p.parse_args()
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    if a.comparison:
        reference(a.root, a.style, a.group)
    else:
        export(a.root, a.style, a.group, a.sample, a.desktop, a.regular)
