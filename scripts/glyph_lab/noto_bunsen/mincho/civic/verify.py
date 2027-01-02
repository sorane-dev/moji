"""Verify the serialized Regular pilot, including every old and new slot."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTCollection, TTFont
from noto_parts import check, sha

from ...components import font
from ...repertoire import FACES, mapping, sequence
from ...static import EM, ORIGIN
from .. import build
from ..inspection.catalog import askey
from . import OFF, SHARED, SIZES, TOTAL, TTC, target
from .merge import drawing

DIRECTIONS = ("ltr", "ttb")


def shaper(file, index=0):
    return hb.Font(hb.Face(hb.Blob.from_file_path(str(file)), index))


def shape(ft, seq, direction, features=None):
    buf = hb.Buffer()
    buf.add_codepoints(list(seq))
    buf.guess_segment_properties()
    buf.language = "ja"
    buf.direction = direction
    hb.shape(ft, buf, features or {})
    return tuple(
        (i.codepoint, i.cluster, p.x_advance, p.y_advance, p.x_offset, p.y_offset)
        for i, p in zip(buf.glyph_infos, buf.glyph_positions, strict=True)
    )


def check_keys(current, after, keys, off, index):
    for seq, slot in keys.items():
        expected = target(index, slot)
        gid = (
            off.get_nominal_glyph(*seq)
            if len(seq) == 1
            else off.get_variation_glyph(*seq)
        )
        check(expected == gid, "Changed mapping " + sequence(seq))
        for direction in DIRECTIONS:
            old = shape(current, seq, direction)
            new = shape(off, seq, direction)
            check(
                tuple((target(index, item[0]), *item[1:]) for item in old) == new,
                f"Changed {direction} shaping for {sequence(seq)}",
            )
        check(seq not in after or after[seq] == expected, "Overlapping keys")
        after[seq] = expected


def layout(mj, single, a, b):
    """Keep every MJ glyph at its original GID. Check optional substitutions too."""
    samples = (
        "名簿（令和）「縦書き」、。あ\u3099か\u3099 AV 1024 offfi Å",
        "日本語。\u3000\uff08\uff09カナガ\U0001b11d",
        "姓乂\U000e0102",
    )
    checked = {}
    for tag in ("GSUB", "GPOS"):
        old, new = mj[tag].table, single[tag].table
        features = [r.FeatureTag for r in old.FeatureList.FeatureRecord]
        check(
            new.Version == 0x10002
            and features == [r.FeatureTag for r in new.FeatureList2.FeatureRecord],
            "Missing OFF5 layout features " + tag,
        )
        for feature in features:
            for text in samples:
                for direction in DIRECTIONS:
                    params = tuple(map(ord, text)), direction, {feature: True}
                    check(shape(a, *params) == shape(b, *params), "Changed " + feature)
        checked[tag] = features
    jp90 = 0
    with (Path(build.__file__).parent / "jp90.tsv").open(encoding="utf8") as stream:
        for r in csv.DictReader(stream, delimiter="\t"):
            cp = int(r["cp"], 16)
            for d in DIRECTIONS:
                params = (cp,), d, {"jp90": True}
                check(shape(a, *params) == shape(b, *params), "Changed jp90 " + r["cp"])
                jp90 += 1
    return {**checked, "jp90_comparisons": jp90}


def source_check(base, current, selected, proof, data):
    """Compare the original two-face font, the edited copy and the approved TTF."""
    changed = {int(r["gid"]): r["id"] for r in data if r["id"] in selected}
    check(len(changed) == len(selected), "Missing approval")
    for i, total in enumerate(SIZES):
        before, after = base[i], current[i]
        check(
            len(before.getGlyphOrder()) == len(after.getGlyphOrder()) == total
            and mapping(before) == mapping(after),
            "Changed glyph order or routes",
        )
        for j in range(total):
            old = drawing(before, j)
            now = drawing(after, j)
            if i and j in changed:
                k = changed[j]
                g = proof["glyf"][k]
                check(
                    old != now
                    and now == (g.compile(None), (EM, g.xMin), (EM, ORIGIN - g.yMax)),
                    "Unapplied or unapproved adjustment " + k,
                )
            else:
                check(old == now, f"Unexpected change {i}/{j}")


def inspect(current, out, inventory):
    path = out / OFF
    off = shaper(path)
    check(
        off.face.glyph_count == TOTAL, "OFF5 support in HarfBuzz 15 or later is needed"
    )
    keys = {}
    sizes = {}
    cmap = {}
    with TTFont(path, lazy=True, checkChecksums=2) as trial:
        for table in trial.reader.tables:
            trial.reader[table]
        check(
            {"GLYF", "LOCA", "MAXP", "HHEA", "HMTX", "VHEA", "VMTX"}
            <= set(trial.keys())
            and trial["MAXP"].numGlyphs == len(trial.getGlyphOrder()) == TOTAL
            and not {"glyf", "gvar", "fvar", "GVAR", "maxp"} & set(trial.keys())
            and trial["OS/2"].usWeightClass == 400,
            "Invalid OFF5 Regular",
        )
        formats = sorted({c.format for c in trial["cmap"].tables})
        check(formats == [12, 14], "Expected full Unicode and low-GID UVS")
        for i, source in enumerate(current):
            baseline = shaper(out / TTC, i)
            encoded = {k: source.getGlyphID(v) for k, v in mapping(source).items()}
            check_keys(baseline, keys, encoded, off, i)
            sizes[FACES[i]] = len(encoded)
            if not i:
                features = layout(source, trial, baseline, off)
            for gid in range(SIZES[i]):
                check(
                    drawing(source, gid) == drawing(trial, target(i, gid)),
                    f"Changed outline or spacing {i}/{gid}",
                )
        cmap = {k: trial.getGlyphID(n) for k, n in mapping(trial).items()}
        check(
            cmap == keys
            and len(keys) == 89324
            and sum(len(s) == 2 for s in keys) == 11498,
            "Incomplete or extended cmap",
        )
        groups = Counter()
        seen = set()
        for r in inventory:
            k = r["id"]
            gid = keys[askey(r["sequence"])]
            check(
                gid == int(r["off5_gid"])
                and gid not in seen
                and gid >= SHARED
                and trial["GLYF"][trial.getGlyphName(gid)].numberOfContours > 0,
                "Empty or merged figure " + k,
            )
            seen.add(gid)
            groups["kana" if k.startswith("MJ09") else k[:2]] += 1
        check(
            groups == {"MJ": 58843, "kana": 286, "GJ": 9420},
            "Administrative drawings missing",
        )
    return {
        "glyphs": TOTAL,
        "source_keys": sizes,
        "distinct_inputs": len(cmap),
        "scalar": len(off.face.unicodes),
        "variation": sum(len(s) == 2 for s in keys),
        "formats": formats,
        "layout": features,
        "shaping_comparisons": 2 * sum(sizes.values()),
        "outline_and_metric_comparisons": sum(SIZES),
        "administrative": dict(groups),
        "harfbuzz": hb.version_string(),
        "verified": True,
    }


def audit(args, out, selected, inventory):
    with (
        TTCollection(args.base / build.FONT, lazy=True) as original,
        TTCollection(out / TTC, lazy=True) as current,
    ):
        if selected:
            with TTFont(args.proof / font.PROOF, lazy=True) as stored:
                source_check(original, current, selected, stored, inventory)
        else:
            source_check(original, current, {}, None, inventory)
        result = inspect(current, out, inventory)
    result["fonts"] = {
        p.name: {"sha256": sha(p), "bytes": p.stat().st_size}
        for p in (out / OFF, out / TTC)
    }
    return result


def raster(out):
    """Compare the two font containers with the same renderer, at two sizes."""
    import freetype as ft
    import numpy as np

    from ..quickproof.run import impression

    check(
        ft.version() >= (2, 15, 0), "FreeType 2.15 or later with OFF5 support is needed"
    )
    sizes = (24, 128)
    single = ft.Face(str(out / OFF))
    check(single.num_glyphs == TOTAL, "Unexpected OFF5 size")
    for member, n in enumerate(SIZES):
        face = ft.Face(str(out / TTC), index=member)
        check(face.num_glyphs == n, "Unexpected source size")
        for j in range(n):
            gid = target(member, j)
            for size in sizes:
                check(
                    np.array_equal(
                        impression(single, gid, size), impression(face, j, size)
                    ),
                    f"Different masks at {size}px for {member}/{j} and {gid}",
                )
    return {
        "freetype": ft.version(),
        "sizes": sizes,
        "comparisons": sum(SIZES) * len(sizes),
    }
