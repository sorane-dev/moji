"""Resume long candidate searches at glyph boundaries.

The fit, contour mix and refinement use the GID from each row and have
no state across glyphs. Chunk only the full, dense faces. Restarting a
sparse exceptional fit is inexpensive. Encode and audit the joined bank.
"""

import shutil
import struct
from pathlib import Path
from tempfile import TemporaryDirectory

from arc_build import COUNTS, UPM
from fit_roster import require
from pan_plan import digest, read, store

HEADER = struct.Struct("<4sII")
COUNT = struct.Struct("<I")
FILES = ("source.bgv", "mid.keep", "fit.tsv")


class Records:
    """Locate point records without loading any C++ data structures."""

    def __init__(self, path, n):
        self.path = path
        self.mask = (path / "mid.keep").read_bytes()
        self.lines = (path / "fit.tsv").read_bytes().splitlines(keepends=True)
        require(len(self.mask) == n and len(self.lines) == n + 1, "incomplete source")
        require(
            all(int(row.split(b"\t", 1)[0]) == i for i, row in enumerate(self.lines[1:])), "sparse records"
        )
        self.offsets = [HEADER.size]
        with (path / "source.bgv").open("rb") as f:
            require(HEADER.unpack(f.read(HEADER.size)) == (b"BGV1", UPM, n), "wrong chunk input")
            for _ in range(n):
                points = COUNT.unpack(f.read(COUNT.size))[0]
                self.offsets.append(f.seek(17 * points, 1))
        require(self.offsets[-1] == (path / "source.bgv").stat().st_size, "truncated point data")

    def write(self, path, start, end):
        path.mkdir()
        (path / "mid.keep").write_bytes(self.mask[start:end])
        with (path / "fit.tsv").open("wb") as f:
            f.write(self.lines[0])
            f.writelines(self.lines[start + 1 : end + 1])
        with (self.path / "source.bgv").open("rb") as src, (path / "source.bgv").open("wb") as dest:
            src.seek(self.offsets[start])
            dest.write(HEADER.pack(b"BGV1", UPM, end - start))
            dest.write(src.read(self.offsets[end] - self.offsets[start]))


def join(out, parts, n, files):
    for name in files:
        header = None
        with (out / name).open("wb") as dst:
            if name == "source.bgv":
                dst.write(HEADER.pack(b"BGV1", UPM, n))
            for start, end, d in parts:
                with (d / name).open("rb") as src:
                    if name == "source.bgv":
                        require(
                            HEADER.unpack(src.read(HEADER.size)) == (b"BGV1", UPM, end - start),
                            "chunk dimensions",
                        )
                    elif name == "mid.keep":
                        require((d / name).stat().st_size == end - start, "chunk decisions")
                    else:
                        line = src.readline()
                        if header is None:
                            header = line
                            dst.write(line)
                        require(header == line, "chunk columns")
                        ids = []
                        for row in src:
                            ids.append(int(row.split(b"\t", 1)[0]))
                            dst.write(row)
                        require(ids == list(range(start, end)), "missing or reordered GIDs")
                        continue
                    shutil.copyfileobj(src, dst)


def compute(run, tool, args, out, settings, batch):
    n = COUNTS[args[1]]
    kind = tool.name
    if (
        not batch
        or batch >= n
        or (kind == "arc_make" and args[5] != 1)
        or (kind == "arc_polish" and (args[2] / "mid.keep").stat().st_size != n)
        or (kind == "arc_mix" and (args[7] / "mid.keep").stat().st_size != n)
    ):
        run(tool, *args)
        return
    require(batch > 0 and kind in ("arc_make", "arc_polish", "arc_mix"), "bad batch request")
    inputs = {"arc_make": (), "arc_polish": (2,), "arc_mix": range(7, len(args))}[kind]
    out_index = 3 if kind == "arc_polish" else 2
    files = FILES if kind == "arc_make" else (*FILES, "counters.tsv")
    refs = {j: Records(args[j], n) for j in inputs}
    parts = []
    for first in range(0, n, batch):
        last = min(n, first + batch)
        folder = out / "batches" / f"{first}-{last}"
        folder.mkdir(exist_ok=True, parents=True)
        parts.append((first, last, folder))
        meta = folder / "done.json"
        if meta.exists():
            info = read(meta)
            if info["setting"] == settings and all(
                (folder / f).is_file() and digest(folder / f) == info["output"][f] for f in files
            ):
                continue
        meta.unlink(missing_ok=True)
        print("GIDs", first, "to", last - 1, flush=True)
        with TemporaryDirectory(dir=folder) as work:
            options = list(args)
            options[out_index] = folder
            if kind == "arc_make":
                options[5] = Path(work) / "mask"
                options[5].write_bytes(bytes(first) + b"\1" * (last - first) + bytes(n - last))
            for j, ref in refs.items():
                options[j] = Path(work) / str(j)
                ref.write(options[j], first, last)
            run(tool, *options)
        store(meta, dict(setting=settings, output={f: digest(folder / f) for f in files}))
    join(out, parts, n, files)
