"""Promote the checked Gothic proof and reproduce it from editable per-glyph sources.

Only fontTools is required to build the OTC from a source archive. The production
proof has a different family name, but its outline, layout and variation tables
must be byte-identical to those in the public collection.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import tempfile
import time
from copy import deepcopy
from pathlib import Path

from fontTools.ttLib import TTCollection
from fontTools.ttLib.sfnt import calcChecksum, readTTCHeader
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.ttLib.tables.TupleVariation import TupleVariation

BASE_HASH = "79c98f51f767e1285d3ccb89b0d38c21a1c689a93d16e93aa63facf22479541d"
BASE_VERSION = "0.22.0"
VERSION = "0.23.0"
FONT_REVISION = 0.23
FILENAME = "BunsenGothic-VF.otc"
FACES = ("MJ", "GJ")
COUNTS = (61360, 9624)
MAC_EPOCH = 2082844800
SFNT_CHECKSUM = 0xB1B0AFBA
CHANGED = {
    "name",
    "head",
    "hhea",
    "vhea",
    "hmtx",
    "vmtx",
    "glyf",
    "loca",
    "gvar",
    "maxp",
}


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, record):
    path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def official_names(old, index):
    """Retain localized family, copyright and license records from the prior release."""
    name = deepcopy(old["name"])
    prefix = "BunsenGothic" + ("GJ" if index else "")
    ps = prefix + "-Regular"
    instances = {
        i.postscriptNameID: name.getDebugName(i.subfamilyNameID)
        for i in old["fvar"].instances
        if i.postscriptNameID != 65535
    }
    values = {3: f"{VERSION};MOJI;{ps}", 5: f"Version {VERSION}", 6: ps, 25: prefix}
    for rec in name.names:
        if rec.nameID in values:
            rec.string = values[rec.nameID].encode(rec.getEncoding())
        elif rec.nameID in instances:
            style = instances[rec.nameID].replace(" ", "")
            rec.string = f"{prefix}-{style}".encode(rec.getEncoding())
    if name.getName(25, 3, 1, 1033) is None:
        name.setName(prefix, 25, 3, 1, 1033)
    return name


def relabel(font, old, index, epoch):
    require(isinstance(epoch, int) and 0 < epoch < 2**32, "Invalid build time")
    font.recalcTimestamp = False
    font["name"] = official_names(old, index)
    font["head"].fontRevision = FONT_REVISION
    font["head"].modified = epoch + MAC_EPOCH


def check_proof(proof, report):
    gate = read(report)
    require(
        gate["sha256"] == digest(proof)
        and gate["bytes"] == proof.stat().st_size
        and gate["base"] == BASE_HASH,
        "Unrelated validation report",
    )
    require(
        gate["geometry_checked"] is True
        and gate["failed"] == []
        and gate["regressions"] == {"checked": 465, "flagged": 0}
        and gate.get("variants", {}).get("distinct_pairs") == 8260,
        "Full sweep, screen and variant checks required",
    )
    require(
        not gate["variants"]["issues"]
        and set(gate["variants"]["weights"]) == {"300", "400", "500", "600", "700"},
        "Missing or failed variant check",
    )
    screen = gate["screen"]
    require(
        screen["sample"] == 48784
        and screen["sources"]["candidate"] == gate["sha256"]
        and screen["sources"]["base"] == BASE_HASH,
        "Incomplete screen check",
    )
    for i, count in enumerate(COUNTS):
        face = gate[f"face-{i}"]
        sweep = face["sweep"]
        require(
            face["count"]
            == sweep["native"]["count"]
            == sweep["pixels"]["count"]
            == count
            # The GJ .notdef is intentionally static. Its GID and outline were
            # checked by gothic_gate.sweep, not inferred from the count here.
            and sweep["failed"] == []
            and sweep["pixels"]["unmoved"] == i
            and not face["tables"]
            and not face["spikes"]
            and not any(
                sweep["native"][k]
                for k in ("original_hits", "new_hits", "winding", "reverse")
            )
            and not any(
                sweep["pixels"][k] for k in ("empty", "lost", "merged", "weight")
            ),
            "Incomplete or failed geometry check",
        )
    for feature, n in {
        "ivs": 11474,
        "default": 122,
        "jp90": 160,
        "mj_pup": 10209,
        "combining_pup": 202,
        "horizontal": 76466,
        "vertical": 76466,
    }.items():
        row = gate["shaping"][feature]
        require(
            row["count"] == n and not row["errors"],
            "Incomplete or failed shaping check",
        )
    return gate


def check_face(old, font, index):
    require(
        set(font.reader.keys()) == set(old.reader.keys()), "Changed table inventory"
    )
    require(
        font["maxp"].numGlyphs == COUNTS[index]
        and old.getGlyphOrder() == font.getGlyphOrder(),
        "Changed glyph order",
    )
    for k in set(old.reader.keys()) - CHANGED:
        require(old.reader[k] == font.reader[k], f"Changed {FACES[index]} {k}")
    require(
        old["head"].unitsPerEm == font["head"].unitsPerEm, "Changed coordinate scale"
    )


def verify_face(old, proof, new, index, epoch):
    check_face(old, new, index)
    tags = tuple(new.reader.keys())
    for tag in tags:
        raw = new.reader[tag]
        if tag == "name":
            require(raw == official_names(old, index).compile(new), "Non-release names")
        elif tag == "head":
            before = proof.reader[tag]
            require(
                raw[:4] + raw[12:28] + raw[36:]
                == before[:4] + before[12:28] + before[36:],
                "Changed non-version header fields",
            )
            require(
                abs(new["head"].fontRevision - FONT_REVISION) < 1 / 65536
                and new["head"].modified == epoch + MAC_EPOCH,
                "Version or time mismatch",
            )
        else:
            require(
                raw == proof.reader[tag], f"Modified {FACES[index]} {tag} after proof"
            )
    return {
        "face": FACES[index],
        "glyphs": COUNTS[index],
        "tables": len(tags),
        "identical_to_proof": sorted(str(x) for x in tags if x not in {"name", "head"}),
    }


def save_collection(collection, path):
    """Keep a valid whole-file checksum when a face is split out verbatim.

    In a TTC the head adjustment is ignored. compact_collection extracts a
    standalone sfnt by subtracting the face offset from each table pointer.
    Account for that change when summing the directory. Table checksums
    already treat the head adjustment as zero.
    """
    collection.save(path, shareTables=False)
    with TTCollection(path, lazy=True) as saved, path.open("r+b") as stream:
        offsets = readTTCHeader(stream).offsetTable
        for font, offset in zip(saved.fonts, offsets, strict=True):
            tables = font.reader.tables
            stream.seek(offset)
            directory = stream.read(12 + 16 * len(tables))
            total = calcChecksum(directory) - offset * len(tables)
            total += sum(t.checkSum for t in tables.values())
            stream.seek(tables["head"].offset + 8)
            stream.write(struct.pack(">I", (SFNT_CHECKSUM - total) & 0xFFFFFFFF))


def promote(base, proof, report, out, epoch):
    """Commit separately named distribution files after checking every table."""
    require(not out.exists() or not any(out.iterdir()), "Use a fresh release directory")
    require(digest(base) == BASE_HASH, "Expected the original Gothic v0.22.0 OTC")
    gate = check_proof(proof, report)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)
        output = work / FILENAME
        with (
            TTCollection(base, lazy=True) as original,
            TTCollection(proof, lazy=True) as c,
        ):
            require(
                len(original.fonts) == len(c.fonts) == 2,
                "Expected independent MJ and GJ faces",
            )
            for i, f in enumerate(c.fonts):
                f.recalcBBoxes = False
                require(" QA" in f["name"].getDebugName(1), "Expected a QA family")
                relabel(f, original[i], i, epoch)
            save_collection(c, output)
        with (
            TTCollection(base, lazy=True) as old,
            TTCollection(proof, lazy=True) as tested,
            TTCollection(output, lazy=True) as new,
        ):
            checks = [
                verify_face(old[i], tested[i], new[i], i, epoch) for i in range(2)
            ]
        require(
            digest(proof) == gate["sha256"] and digest(base) == BASE_HASH,
            "Inputs changed",
        )
        save(
            work / "promotion.json",
            {
                "version": VERSION,
                "epoch": epoch,
                "previous": BASE_VERSION,
                "previous_sha256": BASE_HASH,
                "proof": gate["sha256"],
                "report": digest(report),
                "sha256": digest(output),
                "bytes": output.stat().st_size,
                "checks": checks,
            },
        )
        if out.exists():
            out.rmdir()
        work.rename(out)


def glyph_record(i, name, font):
    g = font["glyf"][name]
    require(
        g.numberOfContours > 0 and not g.program.getBytecode() and max(g.flags) <= 1,
        f"Unsupported edited outline {name}",
    )
    contours = []
    start = 0
    for end in g.endPtsOfContours:
        contours.append(
            [[*g.coordinates[j], g.flags[j]] for j in range(start, end + 1)]
        )
        start = end + 1
    motion = []
    for v in font["gvar"].variations[name]:
        require(list(v.axes) == ["wght"], "Unexpected variation axis")
        motion.append([v.axes["wght"], v.coordinates])
    return {
        "gid": i,
        "name": name,
        "hmtx": font["hmtx"][name],
        "vmtx": font["vmtx"][name],
        "contours": contours,
        "deltas": motion,
    }


def restore_glyph(font, r):
    n = r["name"]
    require(
        0 <= r["gid"] < font["maxp"].numGlyphs and font.getGlyphName(r["gid"]) == n,
        "Unexpected glyph index",
    )
    g = Glyph()
    g.numberOfContours = len(r["contours"])
    require(g.numberOfContours > 0, "Empty glyph")
    g.flags = bytearray()
    points = []
    g.endPtsOfContours = []
    for ring in r["contours"]:
        require(len(ring) >= 3, "Short contour")
        for x, y, flag in ring:
            require(flag in (0, 1), "Unexpected point flag")
            points.append((x, y))
            g.flags.append(flag)
        g.endPtsOfContours.append(len(points) - 1)
    g.coordinates = GlyphCoordinates(points)
    g.program = Program()
    g.recalcBounds(None)
    variables = []
    for region, deltas in r["deltas"]:
        require(
            len(deltas) == len(points) + 4 and len(region) == 3,
            "Incorrect variation length",
        )
        variables.append(
            TupleVariation(
                {"wght": tuple(region)},
                [tuple(p) if p is not None else None for p in deltas],
            )
        )
    font["glyf"][n] = g
    font["gvar"].variations[n] = variables
    font["hmtx"][n] = tuple(r["hmtx"])
    font["vmtx"][n] = tuple(r["vmtx"])


def data_equal(old, cur, name):
    # A lazy Glyph has raw data until expanded. Spaces may have neither
    # raw bytes nor outline coordinates. Compile both without changing bounds.
    a, b = old["glyf"], cur["glyf"]
    if a.glyphs[name].compile(a, False) != b.glyphs[name].compile(b, False):
        return False
    if any(old[k][name] != cur[k][name] for k in ("hmtx", "vmtx")):
        return False
    a, b = (f["gvar"].variations[name] for f in (old, cur))
    return len(a) == len(b) and all(
        x.axes == y.axes and x.coordinates == y.coordinates
        for x, y in zip(a, b, strict=True)
    )


def extract(base, release, out):
    """Write even motion-only differences, including .notdef (GID 0)."""
    require(not out.exists(), "Use a new source directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp) / "sources"
        _extract(base, release, folder)
        folder.rename(out)


def _extract(base, release, out):
    require(digest(base) == BASE_HASH, "Requires the v0.22.0 release")
    details = read(release / "promotion.json")
    fontpath = release / FILENAME
    require(
        digest(fontpath) == details["sha256"] and details["version"] == VERSION,
        "Unverified release",
    )
    out.mkdir(parents=True, exist_ok=False)
    faces = {}
    with (
        TTCollection(base, lazy=True) as previous,
        TTCollection(fontpath, lazy=True) as dist,
    ):
        for i, face in enumerate(FACES):
            old, cur = previous[i], dist[i]
            check_face(old, cur, i)
            path = out / (face + ".jsonl")
            count = 0
            with path.open("w", encoding="utf-8", newline="\n") as sink:
                for gid, n in enumerate(cur.getGlyphOrder()):
                    if data_equal(old, cur, n):
                        continue
                    row = glyph_record(gid, n, cur)
                    sink.write(json.dumps(row, separators=(",", ":")) + "\n")
                    count += 1
            faces[face] = {"sha256": digest(path), "count": count}
            print(face, count, flush=True)
    require(
        digest(fontpath) == details["sha256"] and digest(base) == BASE_HASH,
        "Fonts changed during export",
    )
    save(
        out / "sources.json",
        {
            "version": VERSION,
            "previous_sha256": BASE_HASH,
            "epoch": details["epoch"],
            "faces": faces,
            "sha256": details["sha256"],
        },
    )


def rebuild(base, src, out):
    manifest = read(src / "sources.json")
    require(
        manifest["version"] == VERSION
        and digest(base) == manifest["previous_sha256"] == BASE_HASH,
        "Unexpected base or version",
    )
    require(not out.exists(), "Use a new output file")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        dest = Path(tmp) / FILENAME
        with TTCollection(base, lazy=True) as c:
            for i, face in enumerate(FACES):
                f = c[i]
                relabel(f, f, i, manifest["epoch"])
                path = src / (face + ".jsonl")
                record = manifest["faces"][face]
                require(digest(path) == record["sha256"], "Changed glyph data")
                seen = 0
                last = -1
                with path.open(encoding="utf-8") as rows:
                    for line in rows:
                        row = json.loads(line)
                        require(row["gid"] > last, "Unordered or duplicate glyphs")
                        restore_glyph(f, row)
                        seen += 1
                        last = row["gid"]
                require(seen == record["count"], "Missing glyphs")
            save_collection(c, dest)
        require(
            digest(dest) == manifest["sha256"], "Rebuilt OTC differs from the release"
        )
        require(digest(base) == BASE_HASH, "Base changed during rebuild")
        dest.rename(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    p = subs.add_parser("promote", help="Promote an audited proof to release names")
    p.add_argument("base", type=Path)
    p.add_argument("proof", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument(
        "--epoch",
        type=int,
        default=int(time.time()),
        help="Unix build timestamp in seconds",
    )
    p = subs.add_parser("extract", help="Export editable data for changed glyphs")
    p.add_argument("base", type=Path)
    p.add_argument("release", type=Path)
    p.add_argument("out", type=Path)
    p = subs.add_parser(
        "rebuild", help="Reproduce the distributed OTC from the previous release"
    )
    p.add_argument("base", type=Path)
    p.add_argument("sources", type=Path)
    p.add_argument("out", type=Path)
    a = parser.parse_args()
    if a.action == "promote":
        promote(a.base, a.proof, a.report, a.out, a.epoch)
        print(digest(a.out / FILENAME), FILENAME)
    elif a.action == "extract":
        extract(a.base, a.release, a.out)
    else:
        rebuild(a.base, a.sources, a.out)
        print(digest(a.out), a.out.name)


if __name__ == "__main__":
    main()
