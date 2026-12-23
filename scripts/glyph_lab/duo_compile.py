"""Compile the two-volume edition's independent MJ face.

Copy the complete upstream shaping behavior and advances in original glyph
order. Only the MJ original can supply outlines or layout. Export the
general-purpose editable format also used by the standalone OFL compiler.
"""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from struct import unpack_from

from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.scaleUpem import scale_upem

from duo_ivs import complete
from duo_master import ARCHIVE, LICENSE, MODEL_SHA, SPACES, TERMS, TOTAL, paths
from pan_axis import displacements
from pan_codec import UPEM
from pan_master import dump_records
from pan_package import guard
from pan_plan import digest, reach, read, store
from pan_publish import NOTICE, identity, template
from pan_shapes import WIDTH, chunk_read
from pan_trace import TRACER
from rebuild import VARIANTS, build


def origins(font, names):
    """Reconstruct TrueType vertical origins before replacing 'glyf'."""
    raw = font.reader["glyf"]
    loc = font["loca"].locations
    vmtx = font["vmtx"].metrics
    guard(len(loc) == TOTAL + 1 and font["head"].unitsPerEm == 2048, "unexpected source units")
    result = {}
    for name, a, b in zip(names, loc[:-1], loc[1:], strict=True):
        top = unpack_from(">h", raw, a + 8)[0] if a != b else 0
        result[name] = (top + vmtx[name][1]) * (UPEM // 2048)
    return result


def adapt(font, names):
    y = origins(font, names)
    for key in ("glyf", "loca", "fpgm", "prep", "cvt ", "gasp", "name"):
        del font[key]
    font.setGlyphOrder(names)
    scale_upem(font, UPEM)
    font.sfntVersion = "OTTO"
    fb = FontBuilder(font=font)
    fb.isTTF = False
    fb.setupMaxp()
    head = font["head"]
    head.flags = 1
    head.indexToLocFormat = head.glyphDataFormat = 0
    font["OS/2"].achVendID = "MOJI"
    font["post"].formatType = 3.0
    vor = newTable("VORG")
    vor.majorVersion, vor.minorVersion = 1, 0
    vor.defaultVertOriginY = Counter(y.values()).most_common(1)[0][0]
    vor.VOriginRecords = {k: n for k, n in y.items() if n != vor.defaultVertOriginY}
    font["VORG"] = vor
    return y


def metrics(font, names, origins_y, data):
    h, v = font["hmtx"].metrics, font["vmtx"].metrics
    left = bottom = right = top = 0
    rsb = tsb = bsb = UPEM
    extent = 0
    for name, (glyph, _) in zip(names, data, strict=True):
        points = [point for _, loop in glyph["loops"] for point in loop]
        width, height = h[name][0], v[name][0]
        if not points:
            guard(glyph["gid"] in SPACES, "unverified blank")
            h[name], v[name] = (width, 0), (height, origins_y[name])
            continue
        x, y = zip(*points, strict=True)
        a, b, c, d = min(x), min(y), max(x), max(y)
        left, bottom, right, top = min(left, a), min(bottom, b), max(right, c), max(top, d)
        origin = origins_y[name]
        rsb, tsb, bsb = min(rsb, width - c), min(tsb, origin - d), min(bsb, height - origin + b)
        extent = max(extent, origin - b)
        h[name], v[name] = (width, a), (height, origin - d)
    head, hh, vh = font["head"], font["hhea"], font["vhea"]
    head.xMin, head.yMin, head.xMax, head.yMax = left, bottom, right, top
    hh.minLeftSideBearing, hh.minRightSideBearing, hh.xMaxExtent = left, rsb, right
    vh.minTopSideBearing, vh.minBottomSideBearing, vh.yMaxExtent = tsb, bsb, extent
    os2 = font["OS/2"]
    os2.usWinAscent, os2.usWinDescent = max(os2.usWinAscent, top), max(os2.usWinDescent, -bottom)


def records(root, plan, variable, overlay=None, selected=None):
    directory = root / "pan/Mincho/MJ"
    plan_sha = digest(plan)
    compiler = digest(TRACER)
    for start in range(0, TOTAL, WIDTH):
        if selected is not None and start not in selected:
            continue
        raw = directory / "regular" / f"{start:05}.json.gz"
        doc = chunk_read(raw)
        cfg = doc["config"]
        guard(
            cfg["plan"] == plan_sha
            and cfg["width"] == WIDTH
            and cfg["compiler"] == compiler
            and len(doc["rows"]) == min(WIDTH, TOTAL - start),
            "altered outline provenance",
        )
        if variable:
            moves, meta = displacements(directory / "axis" / f"{start:05}.npz")
            guard(
                meta["input"]["regular"] == digest(raw)
                and meta["input"]["prediction"] == digest(directory / "prediction" / f"{start:05}.npz")
                and meta["model"] == MODEL_SHA
                and not any(m["method"] == "retry" for m in meta["rows"]),
                "unresolved or mismatched displacements",
            )
        for i, r in enumerate(doc["rows"], start):
            kind = "space" if i in SPACES else "notdef" if i == 0 else "bitmap"
            guard(
                r["gid"] == i and r["kind"] == kind and bool(r["loops"]) == (i not in SPACES),
                "invalid slot",
            )
            step = None
            if variable:
                if kind == "bitmap":
                    step = moves.pop(i).tolist()
                    if overlay and i in overlay:
                        step = overlay[i]
                else:
                    n = sum(t.count(1) for t, _ in r["loops"])
                    step = [[[0, 0]] * 3] * n
            yield r, step
        if variable:
            guard(not moves, "unused displacements")


def layout(root, masters, registry):
    original, plan, expected = paths(root)
    folder = masters / "Duo/MJ"
    folder.mkdir(parents=True, exist_ok=True)
    terms = original.parent / TERMS
    guard(digest(terms) == LICENSE, "license text changed")
    (folder / TERMS).write_bytes(terms.read_bytes())
    recipe = dict(
        identity("Duo", "MJ"),
        count=TOTAL,
        original=digest(original),
        archive=ARCHIVE,
        plan=digest(plan),
        model=MODEL_SHA,
        license=LICENSE,
    )
    with TTFont(original, lazy=True, recalcBBoxes=False, recalcTimestamp=False) as font:
        names = font.getGlyphOrder()
        guard(names == [r["id"] for r in expected], "misaligned original")
        recipe["ivd"] = complete(font, registry, folder / "Moji_Joho.tsv")
        sequences = defaultdict(list)
        for seq, gid in reach(font).items():
            sequences[gid].append(" ".join(f"U+{cp:04X}" for cp in seq))
        with (folder / "sources.tsv").open("w", encoding="utf-8") as stream:
            stream.write("gid\toriginal_name\tsequences\n")
            for i, name in enumerate(names):
                stream.write(f"{i}\t{name}\t{' | '.join(sequences[i])}\n")
        credits = font["name"].getDebugName(0).split(" You must")[0] + " " + NOTICE
        coords = adapt(font, names)
        metrics(font, names, coords, records(root, plan, False))
        tags = [
            "maxp",
            "hmtx",
            "hhea",
            "vmtx",
            "vhea",
            "VORG",
            "post",
            "OS/2",
            "cmap",
            "BASE",
            "GPOS",
            "GDEF",
            "GSUB",
        ]
        data = {tag: font.getTableData(tag) for tag in tags}
        for variant in VARIANTS:
            template(folder, recipe, font, variant, dict(data), credits)
    recipe["mapping"] = digest(folder / "sources.tsv")
    store(folder / "layout.json", recipe)
    print("layout", recipe["count"], recipe["bbox"], recipe["mapping"], flush=True)


def compile_face(root, masters, pub):
    original, plan, _ = paths(root)
    folder = masters / "Duo/MJ"
    recipe = read(folder / "layout.json")
    guard(recipe["plan"] == digest(plan) and recipe["original"] == digest(original), "stale layout")
    overlay = {}
    changes = root / "pan/Mincho/MJ/corrections.json"
    if changes.exists():
        info = read(changes)
        guard(info["plan"] == recipe["plan"] and info["model"] == MODEL_SHA, "unverified changes")
        overlay = {int(i): moves for i, moves in info["deltas"].items()}
        guard(all(0 < i < TOTAL and i not in SPACES for i in overlay), "invalid change set")
        recipe["corrections"] = digest(changes)
    recipe["geometry"] = dump_records(folder / "outlines", records(root, plan, True, overlay), TOTAL)
    store(folder / "recipe.json", recipe)
    recipe["compiled"] = build(folder, pub / "Duo")
    store(folder / "recipe.json", recipe)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("masters", type=Path)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("layout").add_argument("registry", type=Path)
    sub.add_parser("compile").add_argument("pub", type=Path)
    opts = vars(p.parse_args())
    {"layout": layout, "compile": compile_face}[opts.pop("action")](**opts)
