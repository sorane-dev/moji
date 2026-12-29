"""Replay reviewed Regular contours on the two independent faces of the Gothic proof.

The MJ ledger may select an unhinted IPAex outline. The GJ ledger has no
access to that donor. A numbered ring retains the source's TrueType points
and flags. In a replacement ring, ~ marks a quadratic control point.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from duo_otc import require
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program

ROOT = Path(__file__).resolve().parent / "proof"
FACES = ("MJ", "GJ")
POINT = re.compile(r"(~?)(-?[0-9]+),(-?[0-9]+)")


@dataclass(frozen=True)
class Edit:
    stage: int
    gid: int
    name: str
    donor: str
    note: str
    rings: tuple[int | str, ...]


def stroke_sources(name):
    """These GJ IDs have no fixed relationship to the IDs used by the OTC."""
    if not re.fullmatch(r"GJ[0-9]{6}", name):
        return ()
    return f"jgj-{name[2:]}", f"gj-catalog/{name}"


def unique_paths(pairs):
    paths = {}
    for key, rings in pairs:
        require(
            key not in paths and isinstance(rings, list) and rings,
            f"Invalid outline {key}",
        )
        paths[key] = rings
    return paths


def ledger(face, sources, root=ROOT):
    """Bind each edit to both the GID and the original public source ID."""
    require(face in FACES, "Unexpected face")
    records = csv.DictReader(sources.decode().splitlines(), delimiter="\t")
    identities = {}
    for r in records:
        gid = int(r["gid"])
        require(gid not in identities, f"Duplicate source GID {gid}")
        identities[gid] = r["name"].upper() if face == "MJ" else r["gj_name"]
    edits = {}
    seen = set()
    paths = json.loads(
        (root / f"{face}.json").read_text(encoding="utf-8"),
        object_pairs_hook=unique_paths,
    )
    require(isinstance(paths, dict), "Expected outline map")
    with (root / f"{face}.tsv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            gid = int(row["gid"])
            require(gid > 0 and gid not in edits, f"Invalid or duplicate GID {gid}")
            require(
                identities.get(gid) == row["id"]
                and row["id"]
                and row["id"] not in seen,
                f"Wrong ID at {gid}",
            )
            seen.add(row["id"])
            donor = row["donor"]
            rings = tuple(paths.pop(row["id"], ()))
            stage = int(row["round"])
            require(
                stage in ({1, 2, 3, 4} if face == "MJ" else {2, 3, 5, 6, 7, 8, 9, 10})
                and row["note"].strip(),
                f"Unexpected proof round or missing note at {gid}",
            )
            if stage == 9:
                # This pass used one of the two named KAGE sources as a
                # guide. Every point, including all later corrections, is
                # recorded here. Never substitute a sibling or a new dump.
                require(
                    face == "GJ"
                    and donor in stroke_sources(row["id"])
                    and rings
                    and all(isinstance(ring, str) for ring in rings),
                    f"Wrong or incomplete GJ stroke source at {gid}",
                )
            elif donor == "self":
                require(rings, "Missing manual contours")
            elif donor == "acgjm-20260818":
                # Curved GJ forms are completely specified in the ledger. No
                # source font is required to replay these replacement contours.
                require(
                    face == "GJ"
                    and stage == 6
                    and rings
                    and all(isinstance(ring, str) for ring in rings),
                    f"Invalid GJ replacement at {gid}",
                )
            else:
                require(
                    face == "MJ" and re.fullmatch(r"aj[0-9]+", donor),
                    "Only MJ may use IPAex",
                )
            edits[gid] = Edit(stage, gid, row["id"], donor, row["note"], rings)
    require(edits and not paths, f"Empty ledger or unreferenced outlines in {face}")
    return edits


def ipaex(archive):
    with ZipFile(BytesIO(archive)) as z:
        (name,) = [p for p in z.namelist() if p.endswith("/ipaexg.ttf")]
        return TTFont(BytesIO(z.read(name)), lazy=True)


def outline(source, rings):
    require(source.numberOfContours > 0, "Expected simple contours")
    g = Glyph()
    g.coordinates = GlyphCoordinates()
    g.flags = bytearray()
    g.endPtsOfContours = []
    g.program = Program()
    g.program.fromBytecode(b"")
    previous = set()
    for ring in rings or range(source.numberOfContours):
        start = len(g.flags)
        if type(ring) is int:
            require(
                0 <= ring < source.numberOfContours and ring not in previous,
                "Invalid or repeated source contour",
            )
            previous.add(ring)
            part = slice(
                source.endPtsOfContours[ring - 1] + 1 if ring else 0,
                source.endPtsOfContours[ring] + 1,
            )
            g.coordinates.extend(source.coordinates[part])
            g.flags.extend(source.flags[part])
        else:
            require(isinstance(ring, str), "Bad contour")
            for point in ring.split():
                match = POINT.fullmatch(point)
                require(match is not None, f"Bad coordinate {point}")
                x, y = map(int, match.group(2, 3))
                require(
                    -32768 <= x <= 32767 and -32768 <= y <= 32767,
                    "Coordinate outside int16",
                )
                g.coordinates.append((x, y))
                g.flags.append(int(not point.startswith("~")))
        require(len(g.flags) - start >= 3, "Short contour")
        g.endPtsOfContours.append(len(g.flags) - 1)
    g.numberOfContours = len(g.endPtsOfContours)
    g.recalcBounds(None)
    return g


def replace(font, gid, glyph):
    """Update only the two side bearings. Preserve both advances and both origins."""
    name = font.getGlyphName(gid)
    old = font["glyf"][name]
    upm = font["head"].unitsPerEm
    width, left = font["hmtx"][name]
    height, top = font["vmtx"][name]
    require(
        (width, height, left) == (upm, upm, old.xMin),
        f"Unexpected ideograph metrics at {gid}",
    )
    # The input's vertical origin can differ from hhea.ascent. In particular
    # MJ010743, MJ016278 and MJ019811 start at 1801, one unit below it.
    origin = top + old.yMax
    head, maxp = font["head"], font["maxp"]
    require(
        head.xMin <= glyph.xMin < glyph.xMax <= head.xMax
        and head.yMin <= glyph.yMin < glyph.yMax <= head.yMax,
        f"New global bounds at {gid}",
    )
    # GJ005212 needs more contours. The smoothed cursive drawings need
    # more points. recalcBBoxes is off to preserve untouched glyph bytes.
    maxp.maxPoints = max(maxp.maxPoints, len(glyph.flags))
    maxp.maxContours = max(maxp.maxContours, glyph.numberOfContours)
    font["hmtx"][name] = width, glyph.xMin
    font["vmtx"][name] = height, origin - glyph.yMax
    font["glyf"][name] = glyph


def edited(font, edit, teacher):
    if edit.donor in ("self", "acgjm-20260818") or (
        edit.stage == 9 and edit.donor in stroke_sources(edit.name)
    ):
        src = font["glyf"][font.getGlyphName(edit.gid)]
    else:
        require(teacher is not None, "Missing IPAex donor")
        require(
            font["head"].unitsPerEm == teacher["head"].unitsPerEm, "Different em sizes"
        )
        src = teacher["glyf"][edit.donor]
    return outline(src, edit.rings)


def apply(font, edits, teacher):
    require("fvar" not in font and "gvar" not in font, "Expected a static font")
    for gid, edit in edits.items():
        replace(font, gid, edited(font, edit, teacher))


def verify(old, new, edits, teacher=None):
    """Compare serialized data, including unencoded and vertical-only glyphs."""
    count = old["maxp"].numGlyphs
    a, b = old.reader["glyf"], new.reader["glyf"]
    x, y = old["loca"].locations, new["loca"].locations
    require(len(x) == len(y) == count + 1, "Wrong loca length")
    changed = {i for i in range(count) if a[x[i] : x[i + 1]] != b[y[i] : y[i + 1]]}
    require(
        changed == edits.keys(), f"Unexpected glyph changes {changed ^ edits.keys()}"
    )
    for gid, edit in edits.items():
        saved = new["glyf"][new.getGlyphName(gid)]
        require(saved == edited(old, edit, teacher), f"Wrong saved outline at {gid}")
    shapes = [new["glyf"][new.getGlyphName(gid)] for gid in edits]
    points = max([old["maxp"].maxPoints] + [len(g.flags) for g in shapes])
    contours = max([old["maxp"].maxContours] + [g.numberOfContours for g in shapes])
    original = old.reader["maxp"]
    require(
        new.reader["maxp"]
        == original[:6]
        + points.to_bytes(2, "big")
        + contours.to_bytes(2, "big")
        + original[10:],
        "Unexpected maxp change",
    )
    for tag in ("hmtx", "vmtx"):
        first, last = old[tag].metrics, new[tag].metrics
        require(first.keys() == last.keys(), "Different glyph inventory")
        for gid in range(count):
            name = old.getGlyphName(gid)
            if gid not in edits:
                require(first[name] == last[name], f"Unexpected {tag} at {gid}")
            else:
                src, glyph = old["glyf"][name], new["glyf"][name]
                shift = (
                    glyph.xMin - src.xMin if tag == "hmtx" else src.yMax - glyph.yMax
                )
                advance, bearing = first[name]
                require(
                    last[name] == (advance, bearing + shift), f"Origin changed at {gid}"
                )
