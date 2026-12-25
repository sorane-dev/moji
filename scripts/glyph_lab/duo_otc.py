"""Pack or recover the two complete Bunsen Mincho Duo v0.10.0 faces.

Only the Python standard library is needed. Each sfnt occupies a single
contiguous region. Its table offsets are the only fields that change. The
OpenType collection format ignores head.checkSumAdjustment, so its original
standalone value can stay in place for a bit-exact reverse operation.
"""

import argparse
import struct
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

HEADER = struct.Struct(">4sIIII")
DIRECTORY = struct.Struct(">4sHHHH")
TABLE = struct.Struct(">4sIII")
FACES = ("MJ", "GJ")
STEMS = {"MJ": "BunsenMinchoDuo-MJ", "GJ": "BunsenMincho-GJ"}
HASHES = {
    "regular": {
        "MJ": "c038f64d2513460a398a6276c34f2d8d5f2af7f565b8f6482063114fa8ba577d",
        "GJ": "db4e5bfa4194db384db2c1d85f116bc067cd6c7d0f5ddecd926d6a959955f145",
    },
    "variable": {
        "MJ": "03362d7294f16923fea25b33301aff9c9a8179978668474581c7f1ac5c015f76",
        "GJ": "852b4d76b7a03e0ef3c30024c2cdb0fb02208ff1889fef91207a432651d8df10",
    },
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def name(group, variant):
    require(variant in HASHES, "unknown variant")
    stems = {**STEMS, "collection": "BunsenMincho-Duo"}
    return (
        stems[group]
        + ("-VF" if variant == "variable" else "")
        + (".otc" if group == "collection" else ".otf")
    )


def digest(path):
    with path.open("rb") as src:
        h = sha256()
        while chunk := src.read(1024**2):
            h.update(chunk)
    return h.hexdigest()


def relocate(stream, length, old_base, new_base, sink=None, *, signature=b"OTTO"):
    """Stream one face and require every table to stay in its own region."""
    require(length >= DIRECTORY.size and length % 4 == 0, "invalid face length")
    header = stream.read(DIRECTORY.size)
    require(len(header) == DIRECTORY.size, "truncated sfnt")
    magic, n, *_ = DIRECTORY.unpack(header)
    require(magic == signature and 0 < n < 4096, "unexpected OpenType outline format")
    size = TABLE.size * n
    records = bytearray(stream.read(size))
    require(len(records) == size and DIRECTORY.size + size <= length, "short table directory")
    spans = []
    tags = []
    for offset in range(0, size, TABLE.size):
        tag, check, absolute, count = TABLE.unpack_from(records, offset)
        relative = absolute - old_base
        require(
            relative >= DIRECTORY.size + size
            and relative % 4 == 0
            and count > 0
            and relative + count <= length,
            f"out-of-face offset for {tag!r}",
        )
        tags.append(tag)
        spans.append((relative, relative + ((count + 3) & ~3)))
        TABLE.pack_into(records, offset, tag, check, relative + new_base, count)
    require(tags == sorted(set(tags)), "duplicate or unsorted tag")
    end = DIRECTORY.size + size
    for start, stop in sorted(spans):
        require(start == end and stop <= length, "shared, overlapping or unreferenced table data")
        end = stop
    require(end == length, "unreferenced trailing data")
    h = sha256()
    for buf in (header, records):
        h.update(buf)
        if sink is not None:
            sink.write(buf)
    remaining = length - DIRECTORY.size - size
    while remaining:
        part = stream.read(min(1024**2, remaining))
        require(part, "truncated table")
        h.update(part)
        if sink is not None:
            sink.write(part)
        remaining -= len(part)
    return h.hexdigest(), len(tags)


def install(tmp, destination):
    destination.parent.mkdir(exist_ok=True, parents=True)
    if destination.exists():
        require(digest(tmp) == digest(destination), f"refusing to replace {destination}")
    else:
        tmp.replace(destination)


def verify(path, expected=None, split=None):
    """Re-create each OTF virtually or in a temporary directory and compare it to the pinned release."""
    with path.open("rb") as src:
        header = src.read(HEADER.size)
        require(len(header) == HEADER.size, "truncated collection")
        magic, version, count, first, second = HEADER.unpack(header)
        size = path.stat().st_size
        require(
            (magic, version, count, first) == (b"ttcf", 0x10000, 2, HEADER.size)
            and first < second < size < 2**32
            and second % 4 == 0,
            "expected an independent MJ + GJ OTC",
        )
        files = {}
        for group, start, stop in (("MJ", first, second), ("GJ", second, size)):
            require(src.tell() == start, "unexpected face boundary")
            if split is None:
                h, tables = relocate(src, stop - start, start, 0)
            else:
                with (split / group).open("xb") as out:
                    h, tables = relocate(src, stop - start, start, 0, out)
            files[group] = {"offset": start, "length": stop - start, "sha256": h, "tables": tables}
    tokens = {g: row["sha256"] for g, row in files.items()}
    matches = [v for v in HASHES if HASHES[v] == tokens]
    require(
        len(matches) == 1 and (expected is None or expected == matches[0]),
        "unexpected Duo faces or variant",
    )
    return {"variant": matches[0], "faces": files, "sha256": digest(path), "bytes": size}


def pack(source, out, variant):
    inputs = []
    for group in FACES:
        file = name(group, variant)
        path = source / group / file
        if not path.is_file():
            path = source / file
        require(digest(path) == HASHES[variant][group], f"wrong input {path.name}")
        inputs.append(path)
    second = HEADER.size + inputs[0].stat().st_size
    require(second + inputs[1].stat().st_size < 2**32, "oversized collection")
    out.mkdir(exist_ok=True, parents=True)
    target = out / name("collection", variant)
    with TemporaryDirectory(dir=out) as temp:
        tmp = Path(temp) / target.name
        with tmp.open("xb") as dst:
            dst.write(HEADER.pack(b"ttcf", 0x10000, 2, HEADER.size, second))
            for path in inputs:
                with path.open("rb") as src:
                    relocate(src, path.stat().st_size, 0, dst.tell(), dst)
        info = verify(tmp, variant)
        install(tmp, target)
    print(target, info["sha256"], flush=True)
    return target


def split(path, out):
    out.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out) as temp:
        temp = Path(temp)
        report = verify(path, split=temp)
        targets = {g: out / g / name(g, report["variant"]) for g in FACES}
        for group, target in targets.items():
            require(
                not target.exists() or digest(target) == report["faces"][group]["sha256"],
                f"conflict {target}",
            )
        for group, target in targets.items():
            install(temp / group, target)
            print(target, report["faces"][group]["sha256"], flush=True)
    return targets


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    make = sub.add_parser("pack")
    make.add_argument(
        "directory", type=Path, help="extracted desktop Duo directory or rebuilt OTF directory"
    )
    make.add_argument("--out", type=Path, default=Path("collections"))
    make.add_argument("--variant", choices=["regular", "variable", "both"], default="both")
    check = sub.add_parser("check")
    check.add_argument("collection", type=Path)
    extract = sub.add_parser("split")
    extract.add_argument("collection", type=Path)
    extract.add_argument("--out", type=Path, default=Path("components"))
    args = p.parse_args()
    if args.action == "pack":
        for choice in HASHES if args.variant == "both" else (args.variant,):
            pack(args.directory, args.out, choice)
    elif args.action == "split":
        split(args.collection, args.out)
    else:
        result = verify(args.collection)
        print(result["variant"], result["sha256"])
        for g in FACES:
            print(g, result["faces"][g])
