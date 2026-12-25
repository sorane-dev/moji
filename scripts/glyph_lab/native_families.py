"""Prepare the exact Bunsen OTCs and expected shaped glyphs for native tests."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from bunsen_families import EDITIONS, VERSION, build
from duo_otc import digest, install, require
from family_package import LAB, RELEASES, release_zip

SAMPLES = {
    "MJ": ("永", "葛", "葛\U000e0102", "博\U000e0103", "、"),
    "GJ": ("\U00100000", "\U0010e9df"),
    "EX": ("\U00031350", "\U000323b0"),
}


def fetch(e, zips):
    """Use public, pinned binary releases. No credentials or rolling sources."""
    name = e.previous + ".zip"
    url = RELEASES + e.previous.rsplit("-v", 1)[1] + "/" + name
    zips.mkdir(exist_ok=True, parents=True)
    if not (zips / name).exists():
        with TemporaryDirectory(dir=zips) as temp:
            dest = Path(temp) / name
            subprocess.run(
                ["curl", "-fsSL", "--retry", "3", "-o", dest, url], check=True
            )
            require(digest(dest) == e.zip_sha, f"download checksum {name}")
            install(dest, zips / name)


def row(file, idx, group):
    from fontTools.ttLib import TTFont
    import uharfbuzz as hb

    with TTFont(file, fontNumber=idx, lazy=True) as font:
        names = font["name"]
        en, ja = (names.getName(1, 3, 1, lang).toUnicode() for lang in (0x409, 0x411))
        postscript = names.getDebugName(6)
    face = hb.Font(hb.Face(file.read_bytes(), idx))

    def glyph(text, vertical):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        buf.language = "ja"
        buf.direction = "ttb" if vertical else "ltr"
        hb.shape(face, buf)
        require(len(buf.glyph_infos) == 1 and buf.glyph_infos[0].codepoint, "glyph")
        return buf.glyph_infos[0].codepoint

    samples = [(s, glyph(s, False), glyph(s, True)) for s in SAMPLES[group]]
    if group == "MJ":
        require(samples[1][1] != samples[2][1], "IVS was not selected")
        require(samples[-1][1] != samples[-1][2], "no vertical substitution")
    return [file.name, idx, en, ja, postscript, samples]


def prepare(zips, output, download):
    checks = LAB / "samples" / f"families-v{VERSION}.json"
    collections = json.loads(checks.read_text(encoding="utf-8"))["collections"]
    approved = {c["name"]: c["sha256"] for c in collections}
    output.mkdir(exist_ok=True, parents=True)
    rows = []
    for e in EDITIONS:
        if download:
            fetch(e, zips)
        source = output / e.source
        with release_zip(zips, e) as z, TemporaryDirectory(dir=output) as tmp:
            path = Path(tmp) / source.name
            with z.open(e.previous + "/" + e.source) as data, path.open("xb") as out:
                shutil.copyfileobj(data, out)
            require(digest(path) == e.source_sha, "source OTC checksum")
            install(path, source)
        build(source, output, e)
        target = output / e.filename
        require(digest(target) == approved[target.name], "rebuilt OTC checksum")
        print(target.name, approved[target.name], flush=True)
        for idx, group in enumerate(e.groups):
            old, new = (row(f, idx, group) for f in (source, target))
            require(old[-1] == new[-1], f"changed glyphs {new[2]}")
            rows.extend([old, new])
    for i in (2, 3, 4):
        require(len({r[i] for r in rows}) == 20, f"duplicate identity field {i}")
    # UTF-8 fixture for both native APIs, with no parsing of font data in C++.
    with (output / "cases.tsv").open("w", encoding="utf-8", newline="\n") as data:
        for *fields, samples in rows:
            for text, glyph, vertical in samples:
                print(*fields, text, glyph, vertical, sep="\t", file=data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zips", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--download", action="store_true", help="fetch missing release ZIPs")
    args = parser.parse_args()
    prepare(args.zips, args.output, args.download)
