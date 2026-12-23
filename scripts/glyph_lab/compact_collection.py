"""Create or split independent OpenType collections with TrueType outlines."""

import argparse
import struct
from pathlib import Path
from tempfile import TemporaryDirectory

from duo_otc import digest, install, relocate, require

SIGNATURE = b"\0\1\0\0"


def inspect(path, split=None):
    size = path.stat().st_size
    with path.open("rb") as stream:
        magic, version, n = struct.unpack(">4sII", stream.read(12))
        require((magic, version) == (b"ttcf", 0x10000) and n in (2, 3), "not a compact collection")
        offsets = [*struct.unpack(">" + n * "I", stream.read(4 * n)), size]
        require(offsets[0] == 12 + 4 * n and size < 2**32, "collection size")
        rows = []
        for i in range(n):
            start, end = offsets[i : i + 2]
            require(start == stream.tell() and start < end <= size, "invalid directory")
            if split is None:
                token, count = relocate(stream, end - start, start, 0, signature=SIGNATURE)
            else:
                with (split / str(i)).open("xb") as part:
                    token, count = relocate(stream, end - start, start, 0, part, signature=SIGNATURE)
            rows.append(dict(offset=start, bytes=end - start, sha256=token, tables=count))
    return rows


def combine(inputs, path):
    require(len(inputs) in (2, 3), "expected MJ/GJ or MJ/GJ/EX")
    sizes = [p.stat().st_size for p in inputs]
    offsets = []
    pos = 12 + 4 * len(inputs)
    for size in sizes:
        offsets.append(pos)
        pos += size
    require(pos < 2**32, "oversized collection")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as d:
        tmp = Path(d) / "collection"
        with tmp.open("wb") as dest:
            dest.write(struct.pack(">4sII" + "I" * len(inputs), b"ttcf", 0x10000, len(inputs), *offsets))
            for part, size, offset in zip(inputs, sizes, offsets, strict=True):
                require(dest.tell() == offset, "bad alignment")
                with part.open("rb") as src:
                    relocate(src, size, 0, offset, dest, signature=SIGNATURE)
        result = inspect(tmp)
        require([digest(p) for p in inputs] == [r["sha256"] for r in result], "not reversible")
        install(tmp, path)
    return result


def extract(path, out):
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as d:
        root = Path(d)
        result = inspect(path, root)
        targets = [out / (path.stem + "-" + group + ".ttf") for group in ["MJ", "GJ", "EX"][: len(result)]]
        for target, row in zip(targets, result, strict=True):
            require(not target.exists() or digest(target) == row["sha256"], f"conflict {target}")
        for i, target in enumerate(targets):
            install(root / str(i), target)
            print(target, result[i]["sha256"])
    return targets


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("collection", type=Path)
    p.add_argument("--split", type=Path)
    p.add_argument("--combine", nargs="+", type=Path)
    args = p.parse_args()
    if args.combine:
        combine(args.combine, args.collection)
    print(inspect(args.collection))
    if args.split:
        extract(args.collection, args.split)
