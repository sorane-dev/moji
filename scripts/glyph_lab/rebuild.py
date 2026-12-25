"""Rebuild a released face from editable masters. Only fontTools is needed.

Usage from the unzipped source tree:
  python rebuild.py Mincho/GJ --out build
  python rebuild.py Mincho/MJ --out build --variant variable
The default reproduces both compiled OTFs and compares reviewed SHA-256s when
present. Use --edited when deliberately working on changed geometry.
"""

import argparse
import gzip
import json
import struct
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString
from fontTools.ttLib import TTFont
from fontTools.ttLib.sfnt import SFNTWriter

from pan_codec import UPEM, cid, program

PEAK = round(16384 / 3) / 16384
REGIONS = [{"wght": (-1.0, -1.0, 0.0)}, {"wght": (0.0, PEAK, 1.0)}, {"wght": (PEAK, 1.0, 1.0)}]
VARIANTS = {"regular": "CFF ", "variable": "CFF2"}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read_file(path, expected=None):
    content = path.read_bytes()
    if expected:
        require(sha256(content).hexdigest() == expected, f"checksum mismatch: {path.name}")
    return content


def hash_file(path):
    with path.open("rb") as f:
        h = sha256()
        while part := f.read(1 << 20):
            h.update(part)
        return h.hexdigest()


def geometries(folder, recipe, edited=False):
    index = json.loads(read_file(folder / "index.json", None if edited else recipe["geometry"]))
    require(index["count"] == recipe["count"], "different glyph count")
    seen = 0
    for block, token in index["blocks"].items():
        require(block == f"{seen:05}.json.gz", "missing or unordered GID block")
        data = read_file(folder / block, None if edited else token)
        for row in json.loads(gzip.decompress(data)):
            require(seen == row["gid"], "reordered glyph program")
            seen += 1
            yield row
    require(seen == recipe["count"], "incomplete master")


def outlines(geometry, recipe, advances, variants):
    count = recipe["count"]
    names = [".notdef"] + [f"cid{i:05}" for i in range(1, count)]
    glyphs = {k: {} for k in variants}
    for name, row, width in zip(names, geometry, advances, strict=True):
        for key, items in glyphs.items():
            motion = row["moves"] if key == "variable" else None
            items[name] = T2CharString(bytecode=program(row["loops"], width, motion))
        if len(glyphs[variants[0]]) % 16384 == 0:
            print(recipe["stem"], "compiled", row["gid"] + 1, flush=True)
    for k in variants:
        fb = FontBuilder(UPEM, isTTF=False)
        fb.font.recalcBBoxes = False
        fb.setupGlyphOrder(names)
        if k == "variable":
            fb.setupNameTable({}, mac=False)
            fb.setupFvar([("wght", 300, 400, 700, "Weight")], [])
            fb.setupCFF2(glyphs[k], regions=REGIONS)
        else:
            cid(
                fb,
                recipe["prefix"],
                recipe["family"],
                glyphs[k],
                recipe["bbox"],
                version=recipe["version"],
                postscript=recipe["postscript"],
            )
        tag = VARIANTS[k]
        data = fb.font.getTableData(tag)
        del glyphs[k]
        yield k, data


def pack(path, tables):
    with path.open("w+b") as f:
        w = SFNTWriter(f, len(tables), sfntVersion="OTTO")
        for tag, value in sorted(tables.items()):
            w[tag] = value
        w.close()


def load_tables(folder, spec, edited):
    result = {}
    for tag, token in spec.items():
        require(len(tag) == 4 and tag not in VARIANTS.values(), "invalid template table")
        filename = tag.encode("ascii").hex() + ".bin"
        result[tag] = read_file(folder / filename, None if edited else token)
    require({"maxp", "head", "hmtx", "hhea", "cmap", "name"} <= result.keys(), "missing required tables")
    return result


def advance_widths(tables, count):
    require(struct.unpack_from(">H", tables["maxp"], 4)[0] == count, "maxp count changed")
    require(struct.unpack_from(">H", tables["head"], 18)[0] == UPEM, "wrong unitsPerEm")
    n = struct.unpack_from(">H", tables["hhea"], 34)[0]
    require(0 < n <= count, "invalid hhea count")
    widths = [struct.unpack_from(">H", tables["hmtx"], 4 * i)[0] for i in range(n)]
    return widths + [widths[-1]] * (count - n)


def build(folder, out, variant="both", edited=False):
    recipe = json.loads((folder / "recipe.json").read_bytes())
    stem = recipe["stem"]
    require(stem.isascii() and stem.replace("-", "").isalnum(), "invalid family name")
    variants = list(VARIANTS) if variant == "both" else [variant]
    tables = {k: load_tables(folder / k, recipe["tables"][k], edited) for k in variants}
    widths = advance_widths(tables[variants[0]], recipe["count"])
    require(
        all(advance_widths(t, recipe["count"]) == widths for t in tables.values()), "inconsistent advances"
    )
    out.mkdir(exist_ok=True, parents=True)
    stream = geometries(folder / "outlines", recipe, edited)
    result = {}
    with TemporaryDirectory(dir=out) as td:
        for k, cff in outlines(stream, recipe, widths, variants):
            dest = out / (stem + ("-VF" if k == "variable" else "") + ".otf")
            tmp = Path(td) / dest.name
            tag = VARIANTS[k]
            tables[k][tag] = cff
            pack(tmp, tables[k])
            del tables[k][tag]
            digest = hash_file(tmp)
            if not edited and "compiled" in recipe:
                require(digest == recipe["compiled"][k], "rebuilt binary differs from release")
            with TTFont(tmp, lazy=True) as face:
                require(
                    len(face.getGlyphOrder()) == recipe["count"]
                    and tag in face
                    and face["name"].getDebugName(1) == recipe["family"],
                    "unreadable output",
                )
            result[k] = digest
            print(dest.name, digest, flush=True)
            tmp.replace(dest)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path, default=Path("build"))
    ap.add_argument("--variant", choices=["regular", "variable", "both"], default="both")
    ap.add_argument("--edited", action="store_true")
    build(**vars(ap.parse_args()))
