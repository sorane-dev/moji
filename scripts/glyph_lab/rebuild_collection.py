"""Reproduce a released Pan-CJK collection with Python and fontTools.

The public OTFs can be used on their own. This optional packer implements
the stable table ordering in moji-kage-font/src/collection.rs so rebuilding
the OTC does not require installing a Rust toolchain.
"""

import argparse
import json
import struct
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont

from rebuild import build, hash_file, require

VOLUMES = ("MJ", "GJ", "EX")


def assemble(files, target):
    # Version 1 TTC, table directories adjacent, followed by first-use blobs.
    require(len(files) == len(VOLUMES), "expected three independent faces")
    directories = []
    offsets = []
    cursor = 12 + 4 * len(files)
    for path in files:
        offsets.append(cursor)
        with path.open("rb") as stream:
            version, n = struct.unpack(">4sH", stream.read(6))
            require(version == b"OTTO" and 0 < n < 4096, "invalid standalone CFF font")
            stream.seek(0)
            directory = bytearray(stream.read(12 + n * 16))
            require(len(directory) == 12 + n * 16, "truncated directory")
            directories.append(directory)
            cursor += len(directory)
    blobs = {}
    for directory, path in zip(directories, files, strict=True):
        with TTFont(path, checkChecksums=2, lazy=True) as face:
            for off in range(12, len(directory), 16):
                tag = directory[off : off + 4].decode("ascii")
                raw = face.reader[tag]
                if tag == "head":
                    raw = raw[:8] + b"\x00" * 4 + raw[12:]
                key = tag, raw
                if key not in blobs:
                    blobs[key] = cursor
                    cursor += (len(raw) + 3) & ~3
                struct.pack_into(">I", directory, off + 8, blobs[key])
    with target.open("wb") as stream:
        stream.write(struct.pack(">4sII", b"ttcf", 0x10000, len(files)))
        for off in offsets:
            stream.write(struct.pack(">I", off))
        for directory in directories:
            stream.write(directory)
        for (_, raw), off in blobs.items():
            require(stream.tell() == off, "unexpected table offset")
            stream.write(raw)
            stream.write(b"\x00" * (-len(raw) % 4))
        require(stream.tell() == cursor, "incomplete output")


def collect(folder, out, variant="both", edited=False, from_otfs=False):
    spec = json.loads((folder / "collection.json").read_bytes())
    style = spec["style"]
    require(style in ("Mincho", "Gothic"), "unsupported family")
    require(not (edited and from_otfs), "--from-otfs expects unedited release binaries")
    variants = ["regular", "variable"] if variant == "both" else [variant]
    inputs = {k: [] for k in variants}
    for group in VOLUMES:
        src = folder / group
        recipe = json.loads((src / "recipe.json").read_bytes())
        stem = "Bunsen" + style + "-" + group
        require(recipe["stem"] == stem, "incorrect face or order")
        if not from_otfs:
            build(src, out, variant, edited)
        for k in variants:
            path = out / (stem + ("-VF" if k == "variable" else "") + ".otf")
            if not edited:
                require(hash_file(path) == recipe["compiled"][k], "standalone mismatch")
            inputs[k].append(path)
    with TemporaryDirectory(dir=out) as temp:
        for k, files in inputs.items():
            name = "Bunsen" + style + "-PanCJK" + ("-VF" if k == "variable" else "") + ".otc"
            tmp = Path(temp) / name
            assemble(files, tmp)
            digest = hash_file(tmp)
            if not edited:
                require(spec["compiled"][k] == digest, "collection mismatch")
            tmp.replace(out / name)
            print(name, digest, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--out", type=Path, default=Path("build"))
    p.add_argument("--variant", choices=["regular", "variable", "both"], default="both")
    p.add_argument("--edited", action="store_true")
    p.add_argument("--from-otfs", action="store_true", help="pack existing, unmodified OTFs in --out")
    collect(**vars(p.parse_args()))
