"""Build Bunsen Mincho v0.23.0 (unhinted MJ + GJ) from the published v0.22.0 OTC.

Requires fontTools 4.69.1. The source ledger addresses existing gvar records,
not glyf coordinates. Do not run the v0.14 -> v0.22 enhancements a second time.
"""

from __future__ import annotations

import argparse
import csv
import struct
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_v_a_r import compileGlyph_
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from compact_collection import combine
from duo_otc import digest, install, require

VERSION = "0.23.0"
FILENAME = "BunsenMincho-VF.otc"
PREVIOUS = "BunsenMincho-v0.22.0"
BASE_SHA = "55d785ec6e740a0b959b1a1a9a16c5fc1196cbf8cf0f56c75aea181e888f1298"
MODIFIED = 3881228400  # 2026-12-28 00:00 JST, seconds from the Mac epoch
COUNTS = {"MJ": 61360, "GJ": 9422}
LEDGER = Path(__file__).with_name("mincho_motion.tsv")


@dataclass(frozen=True)
class Edit:
    source: str
    first_wght: int
    record: int
    point: int
    old: tuple[int, int]
    new: tuple[int, int]


def read_edits(path=LEDGER):
    edits = {face: {} for face in COUNTS}
    seen = set()
    with path.open(encoding="utf-8", newline="") as stream:
        rows = csv.reader(stream, delimiter="\t")
        require(
            next(rows, None)
            == [
                "face",
                "gid",
                "source",
                "first_wght",
                "record",
                "point",
                "old_x",
                "old_y",
                "new_x",
                "new_y",
            ],
            "Invalid Mincho ledger header",
        )
        for face, gid, name, first, record, point, *values in rows:
            gid, first, record, point = map(int, (gid, first, record, point))
            key = (face, gid, record, point)
            require(
                face in COUNTS
                and 0 < gid < COUNTS[face]
                and record >= 0
                and point >= 0,
                f"Invalid address {key}",
            )
            require(key not in seen, f"Duplicate edit {key}")
            seen.add(key)
            x, y, nx, ny = map(int, values)
            require(
                (x, y) != (nx, ny) and 300 <= first <= 700 and first != 400,
                f"Invalid change {key}",
            )
            group = edits[face].setdefault(gid, [])
            require(
                name.startswith(face)
                and (
                    not group or (group[0].source, group[0].first_wght) == (name, first)
                ),
                f"Inconsistent source {key}",
            )
            group.append(Edit(name, first, record, point, (x, y), (nx, ny)))
    require(all(edits.values()), "Missing Mincho face")
    return edits


def apply(records, changes):
    for edit in changes:
        require(0 <= edit.record < len(records), "Unknown gvar record")
        record = records[edit.record]
        require(0 <= edit.point < len(record.coordinates) - 4, "Not an outline point")
        require(
            record.coordinates[edit.point] == edit.old, f"Unexpected delta at {edit}"
        )
        record.coordinates[edit.point] = edit.new


def patch_gvar(font, edits):
    """Re-encode only edited glyphs. Keep all other records and shared tuples verbatim.

    Both pinned faces use a single axis and 32-bit offsets. Reading all 70,782
    variation records into Python at once would need several GB of memory.
    """
    table = font["gvar"]
    raw = font.reader["gvar"]
    start = table.offsetToGlyphVariationData
    count = table.glyphCount
    require(
        table.version == 1
        and table.flags == 1
        and table.axisCount == 1
        and table.offsetToSharedTuples == 20 + 4 * (count + 1)
        and start == table.offsetToSharedTuples + 2 * table.sharedTupleCount,
        "Unexpected gvar format",
    )
    indices = {
        raw[j : j + 2]: i
        for i, j in enumerate(range(table.offsetToSharedTuples, start, 2))
    }
    data = bytearray(raw)
    for gid, changes in edits.items():
        a, b = struct.unpack_from(">II", raw, 20 + 4 * gid)
        name = font.getGlyphName(gid)
        records = table.variations[name]
        require(font["glyf"][name].numberOfContours > 0, "Expected a simple glyph")
        apply(records, changes)
        block = compileGlyph_(2, records, 0, ["wght"], indices)
        # These edits fit the original blocks, including padding. Never shift
        # the offset table or overwrite part of an adjacent glyph.
        require(len(block) == b - a, f"Unexpected gvar length for {gid}")
        data[start + a : start + b] = block
    return bytes(data)


def update_version(font):
    names = font["name"]
    versions = {
        3: f"MOJI:{names.getDebugName(1)} VF:Version {VERSION}",
        5: f"Version {VERSION}",
    }
    for rec in names.names:
        if rec.nameID in versions:
            rec.string = versions[rec.nameID].encode(rec.getEncoding())
    font["head"].fontRevision = 0.23
    font["head"].modified = MODIFIED


def build(source, output):
    require(
        digest(source) == BASE_SHA, "Expected the unmodified v0.22.0 regular Mincho OTC"
    )
    edits = read_edits()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        parts = []
        for i, (face, count) in enumerate(COUNTS.items()):
            path = Path(tmp) / (face + ".ttf")
            # Keep a separate writer so decompiling glyphs for inspection cannot
            # inadvertently change their original encoding, flags or padding.
            with (
                TTFont(source, fontNumber=i, lazy=True) as original,
                TTFont(
                    source,
                    fontNumber=i,
                    lazy=True,
                    recalcTimestamp=False,
                    recalcBBoxes=False,
                ) as font,
            ):
                require(original["maxp"].numGlyphs == count, f"Unexpected {face} count")
                gvar = DefaultTable("gvar")
                gvar.data = patch_gvar(original, edits[face])
                font["gvar"] = gvar
                update_version(font)
                font.save(path)
            parts.append(path)
        candidate = Path(tmp) / FILENAME
        faces = combine(parts, candidate)
        install(candidate, output)
    return faces


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source", type=Path, help="BunsenMincho-v0.22.0/BunsenMincho-VF.otc"
    )
    parser.add_argument("output", type=Path, help="New BunsenMincho-VF.otc")
    args = parser.parse_args()
    build(args.source, args.output)
    print(digest(args.output), args.output)
