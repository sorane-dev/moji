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


def row(file, idx, group, extra=()):
    import uharfbuzz as hb
    from fontTools.ttLib import TTFont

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

    samples = [(s, glyph(s, False), glyph(s, True)) for s in SAMPLES[group] + extra]
    if group == "MJ":
        require(samples[1][1] != samples[2][1], "IVS was not selected")
        require(samples[4][1] != samples[4][2], "no vertical substitution")
    return [file.name, idx, en, ja, postscript, samples]


def prepare_preview(zips, output):
    """Co-load the v0.24.0 and preview OTCs in the same native font collection."""
    from bunsen_preview import preview, unpack
    from probe_bunsen_024 import EXPECTED, KANA, PUP, build_trials

    hashes = {
        "Gothic": "97b87e5204aef6f8ec586c3373abd9b64bb585aba1bb33413dd74ebaa738143b",
        "Mincho": "b4683bcd62a5ad9b038cd7cda5f0573c539a01cdcfe1be3795c9f1dc80031013",
    }
    output.mkdir(exist_ok=True, parents=True)
    extra = tuple("".join(map(chr, key)) for key in (*EXPECTED, KANA, PUP))
    rows = []
    with TemporaryDirectory(dir=output) as tmp:
        folder = Path(tmp)
        sources = [unpack(zips, folder, kind)[0] for kind in hashes]
        trials = build_trials(*sources, folder)
        for kind, source, trial in zip(hashes, sources, trials, strict=True):
            target = preview(trial, folder, kind)
            require(digest(target) == hashes[kind], f"wrong {kind} preview")
            for path in (source, target):
                install(path, output / path.name)
                mode = "static" if path == target and kind == "Gothic" else "vf"
                for idx, group in enumerate(("MJ", "GJ")):
                    added = extra if path == target and group == "MJ" else ()
                    fields = row(output / path.name, idx, group, added)
                    if added:
                        require(
                            fields[-1][-1] == (chr(PUP[0]), 1860, 1908),
                            "unexpected PUP",
                        )
                        require(fields[-1][-2][1:] == fields[-1][-1][1:], "kana differ")
                    rows.append((*fields, mode))
    for i in (2, 3, 4):
        require(len({r[i] for r in rows}) == 8, f"duplicate preview identity field {i}")
    with (output / "cases.tsv").open("w", encoding="utf-8", newline="\n") as data:
        for *fields, samples, mode in rows:
            for text, glyph, vertical in samples:
                print(*fields, text, glyph, vertical, mode, sep="\t", file=data)


MIGRATION = {
    "MJ": (
        "揖\U000e0101",
        "屠\U000e0102",
        "攝\U000e0102",
        "攝\U000e0104",
        "攝\U000e0105",
        "註\U000e0103",
        "赳\U000e0104",
        "遁\U000e0105",
        "龜\U000e0103",
        "龜\U000e0104",
    ),
    "GJ": tuple(
        map(chr, (0x10021C, 0x100226, 0x106E5C, 0x106E5D, 0x1089A2, 0x109B8D, 0x10E9B3))
    ),
}


def prepare_candidates(zips, output):
    """Use independent process-local collections for families with identical names."""
    import bunsen_candidates as candidates
    from bunsen_preview import unpack
    from probe_bunsen_024 import EXPECTED, KANA, PUP

    extra = tuple("".join(map(chr, seq)) for seq in (*EXPECTED, KANA, PUP))
    output.mkdir(exist_ok=True, parents=True)
    runs = {"stable": [], "candidate": []}
    with TemporaryDirectory(dir=output) as tmp:
        folder = Path(tmp)
        stable = folder / "stable"
        stable.mkdir()
        for kind in candidates.EDITIONS:
            original, _ = unpack(zips, stable, kind)
            source, files = candidates.unpack(zips, folder, kind)
            target, changes = candidates.build(source, folder, kind, files)
            candidates.validate(source, target, kind, changes, files)
            for label, path in (("stable", original), ("candidate", target)):
                mode = "static" if label == "candidate" and kind == "Gothic" else "vf"
                for idx, group in enumerate(candidates.FACES):
                    added = extra if label == "candidate" and group == "MJ" else ()
                    entry = row(path, idx, group, MIGRATION[group] + added)
                    if added:
                        require(
                            entry[-1][-1][1:] == entry[-1][-2][1:] == (1860, 1908),
                            "unexpected kana or PUP glyph",
                        )
                    runs[label].append((*entry, mode))
                install(path, output / label / path.name)
    for old, new in zip(*runs.values(), strict=True):
        require(old[1:5] == new[1:5], "changed native family or PostScript name")
        require(old[5] == new[5][: len(old[5])], f"changed glyphs in {new[2]}")
    for label, cases in runs.items():
        for col in (2, 3, 4):
            require(
                len({r[col] for r in cases}) == 4, f"duplicate identity field {col}"
            )
        with (output / label / "cases.tsv").open(
            "w", encoding="utf-8", newline="\n"
        ) as data:
            for *fields, samples, mode in cases:
                for text, glyph, vertical in samples:
                    print(
                        *fields, text, glyph, vertical, mode, label, sep="\t", file=data
                    )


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
    parser.add_argument(
        "--download", action="store_true", help="fetch missing release ZIPs"
    )
    task = parser.add_mutually_exclusive_group()
    task.add_argument(
        "--preview-025", action="store_true", help="rebuild from local v0.24.0 ZIPs"
    )
    task.add_argument(
        "--candidates",
        action="store_true",
        help="test v0.24.0 then the RC and proof from preview.1",
    )
    args = parser.parse_args()
    if args.candidates:
        prepare_candidates(args.zips, args.output)
    elif args.preview_025:
        prepare_preview(args.zips, args.output)
    else:
        prepare(args.zips, args.output, args.download)
