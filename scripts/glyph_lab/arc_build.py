"""Build a variable three-face Pan-CJK OTC from the published OFL v0.10.0.

All IDs, cmap, UVS, substitutions, axis range and instances come from the
same released collection. There is no dependency on the Duo originals.
"""

import argparse
from pathlib import Path

import numpy as np
from arc_alias import deduplicate
from compact_build import DATE, raw
from compact_collection import combine
from fit_roster import require
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.ttLib.sfnt import SFNTWriter
from fontTools.ttLib.tables.otBase import USE_HARFBUZZ_REPACKER
from pan_plan import digest, reach, store, vertical

VERSION = "0.12.0"
LIMIT = 128_000_000
GROUPS = ("MJ", "GJ", "EX")
COUNTS = (65471, 9422, 51002)
UPM = 4096
PEAK = {"Mincho": 4731, "Gothic": 7156}
SOURCE = {
    "Mincho": "672bcc8225d1f59952c27d6921fbd377cf7fb89fbebc2dcbe004a9906446fb53",
    "Gothic": "b3ec551f6e1cd696558943196b56c592e8d5c987887aa870c351fcac4286a08b",
}


# Table-only records for a self-contained source archive. These are
# rebuild inputs, not installable fonts. Every non-outline table comes
# from the pinned v0.10.0 face, with a fresh head checksum adjustment.
LAYOUT = {
    "Mincho": {
        "MJ": "e90834e4f3b8aeb01b04297dc8b40c2e5c3bf48d332e62bdfad2eaa8e2e3ac75",
        "GJ": "eae2ac019e73af819940526d308cf6f8b6bddd11596b6f118d37787619df6e04",
        "EX": "620d11d75e89548ed9858fe1ca8c3d5b01f4ae3b7b48dbc8bddd1c953f66ed06",
    },
    "Gothic": {
        "MJ": "bef81ec08ddc0d46cadc1ac325291ff666989fbbdb8ddace3ad6c7df680ce642",
        "GJ": "7dca7e3b4d4f266a83191d7abd2368e750feb4d734e76e0594ee308613992cff",
        "EX": "99c4e30d94bdb486ed952adbfa206ee1443a4ec80c423afc85e30baecdc50184",
    },
}


def check_reference(old, style):
    if old.is_dir():
        for group, expected in LAYOUT[style].items():
            require(digest(old / (group + ".layout")) == expected, "unexpected layout input")
    else:
        require(digest(old) == SOURCE[style], "unexpected source")


def extract_layout(old, style, dest):
    require(digest(old) == SOURCE[style], "wrong layout source")
    dest.mkdir(parents=True, exist_ok=True)
    for i, g in enumerate(GROUPS):
        path = dest / (g + ".layout")
        with TTFont(old, fontNumber=i, lazy=True) as f, path.open("w+b") as stream:
            writer = SFNTWriter(stream, len(f.reader.tables) - 1, f.sfntVersion)
            for t in f.reader.tables:
                if t != "CFF2":
                    writer[t] = f.reader[t]
            writer.close()
    check_reference(dest, style)


def title(style, group):
    return f"Bunsen {style} Pan Compact {group}"


def label(names, style, group):
    old = f"Bunsen {style} {group}"
    new = title(style, group)
    jp = "文選明朝" if style == "Mincho" else "文選ゴシック"
    for name in names.names:
        value = name.toUnicode()
        value = value.replace("0.10.0", VERSION).replace(old, new)
        value = value.replace(old.replace(" ", ""), new.replace(" ", ""))
        value = value.replace(jp + " " + group, jp + " 広域軽量版 " + group)
        name.string = value.encode(name.getEncoding())
    return new.replace(" ", "")


def metrics(f, order, bounds):
    # Derive side bearings from the actual integer control bounds, including
    # off-curve extrema. No horizontal or vertical advance deltas.
    xmin, ymin, xmax, ymax, contours, points = bounds.T
    present = contours > 0
    require(np.array_equal(present, points > 0), "inconsistent contour count")
    h = f["head"]
    h.xMin, h.yMin, h.xMax, h.yMax = map(int, (xmin.min(), ymin.min(), xmax.max(), ymax.max()))
    h.indexToLocFormat = 1
    h.flags = 3
    h.fontRevision = 0.12
    h.modified = DATE
    f["OS/2"].achVendID = "MOJI"
    require(not f["VORG"].VOriginRecords, "unexpected vertical exceptions")
    origin = f["VORG"].defaultVertOriginY
    del f["VORG"]
    ha = np.array([f["hmtx"][key][0] for key in order])
    va = np.array([f["vmtx"][key][0] for key in order])
    lsb, tsb = xmin, origin - ymax
    # Empty glyphs retain the same origin.
    for matrix, advance, side in [("hmtx", ha, lsb), ("vmtx", va, tsb)]:
        f[matrix].metrics = {key: (int(w), int(b)) for key, w, b in zip(order, advance, side, strict=True)}
    he, ve = f["hhea"], f["vhea"]
    he.advanceWidthMax = int(ha.max())
    he.minLeftSideBearing = int(lsb[present].min())
    he.minRightSideBearing = int((ha - xmax)[present].min())
    he.xMaxExtent = int(xmax[present].max())
    ve.advanceHeightMax = int(va.max())
    ve.minTopSideBearing = int(tsb[present].min())
    ve.minBottomSideBearing = int((va - tsb - (ymax - ymin))[present].min())
    ve.yMaxExtent = int((tsb + ymax - ymin)[present].max())
    f["maxp"] = mp = newTable("maxp")
    mp.tableVersion = 0x10000
    mp.numGlyphs = len(order)
    mp.maxPoints = int(points.max())
    mp.maxContours = int(contours.max())
    mp.maxCompositePoints = mp.maxCompositeContours = 0
    mp.maxZones = 1
    mp.maxTwilightPoints = mp.maxStorage = mp.maxFunctionDefs = mp.maxInstructionDefs = 0
    mp.maxStackElements = mp.maxSizeOfInstructions = 0
    mp.maxComponentElements = mp.maxComponentDepth = 0


def variation_map(f, peak):
    f["avar"] = avar = newTable("avar")
    avar.segments = {"wght": {-1.0: -1.0, 0.0: 0.0, 5461 / 16384: peak / 16384, 1.0: 1.0}}


def face(old, style, idx, folder, dest, aliases=None):
    group = GROUPS[idx]
    with (folder / "boxes.tsv").open() as src:
        upm, n, peak = map(int, src.readline().split())
        bounds = np.loadtxt(src, dtype=np.int64)
    require((upm, n, peak) == (UPM, COUNTS[idx], PEAK[style]), "wrong master dimensions")
    require(bounds.shape == (n, 6), "incomplete boxes")
    metadata = old.is_dir()
    infile = old / (group + ".layout") if metadata else old
    with TTFont(
        infile, fontNumber=-1 if metadata else idx, lazy=True, recalcBBoxes=False, recalcTimestamp=False
    ) as f:
        # Use one GPOS packing order whether or not the optional HarfBuzz
        # bindings used by the QA suite are present on the build host.
        f.cfg[USE_HARFBUZZ_REPACKER] = False
        order = f.getGlyphOrder()
        require(
            len(order) == n and f["head"].unitsPerEm == 16384 and ("CFF2" in f) != metadata,
            "not Pan-CJK v0.10.0",
        )
        expected = reach(f), vertical(f)
        keep = {t: f.reader[t] for t in ["cmap", "GSUB", "STAT"] if t in f}
        if not metadata:
            del f["CFF2"]
        f.sfntVersion = "\0\1\0\0"
        scale_upem(f, upm)
        metrics(f, order, bounds)
        ps = label(f["name"], style, group)
        for t, blob in keep.items():
            raw(f, t, blob)
        tables = {t: (folder / t).read_bytes() for t in ("glyf", "loca", "gvar")}
        if aliases is not None:
            tables, aliases[group] = deduplicate(f, order, bounds, tables)
        for t, data in tables.items():
            raw(f, t, data)
        variation_map(f, peak)
        path = dest / (ps + "-VF.ttf")
        f.save(path, reorderTables=False)
    with TTFont(path, lazy=True) as check:
        require(
            check["maxp"].numGlyphs == n and (reach(check), vertical(check)) == expected, "changed coverage"
        )
    print(path.name, path.stat().st_size, flush=True)
    return path


def build(old, style, root, out):
    check_reference(old, style)
    out.mkdir(parents=True, exist_ok=True)
    aliases = {}
    parts = [face(old, style, i, root / group, out, aliases) for i, group in enumerate(GROUPS)]
    dest = out / f"Bunsen{style}-PanCJK-Compact-VF.otc"
    records = combine(parts, dest)
    manifest = dict(
        style=style,
        version=VERSION,
        sha256=digest(dest),
        bytes=dest.stat().st_size,
        faces=records,
        aliases=aliases,
    )
    store(dest.with_suffix(".json"), manifest)
    print(dest, manifest["bytes"], manifest["sha256"], flush=True)
    return dest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("old", type=Path)
    p.add_argument("style", choices=SOURCE)
    for key in ("root", "out"):
        p.add_argument(key, type=Path)
    build(**vars(p.parse_args()))
