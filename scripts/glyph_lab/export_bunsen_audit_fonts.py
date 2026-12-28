#!/usr/bin/env python3
"""Export the MJ and GJ variable faces for the public Bunsen audit page."""

from __future__ import annotations

import argparse
from pathlib import Path

import brotli
import fontTools.ttLib.woff2 as woff2
from fontTools.ttLib import TTFont


FACES = {
    "mincho": (("BunsenMincho-MJ-VF.woff2", 0), ("BunsenMincho-GJ-VF.woff2", 1)),
    "gothic": (("BunsenGothic-MJ-VF.woff2", 0), ("BunsenGothic-GJ-VF.woff2", 1)),
}


def export(source: Path, output: Path, style: str) -> list[Path]:
    output.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, face_index in FACES[style]:
        font = TTFont(source, fontNumber=face_index, recalcTimestamp=False)
        if "fvar" not in font or not any(axis.axisTag == "wght" for axis in font["fvar"].axes):
            raise ValueError(f"{source} face {face_index} has no wght axis")
        font.flavor = "woff2"
        target = output / filename
        font.save(target)
        with TTFont(target) as check:
            if "fvar" not in check or check["maxp"].numGlyphs != font["maxp"].numGlyphs:
                raise ValueError(f"WOFF2 round trip failed: {target}")
        paths.append(target)
    return paths


def set_compression_quality(quality: int) -> None:
    # fontTools currently uses Brotli's maximum quality for WOFF2. At audit
    # font sizes that is very slow and barely changes the browser transfer size.
    class BrotliAtQuality:
        MODE_GENERIC = brotli.MODE_GENERIC
        MODE_TEXT = brotli.MODE_TEXT
        MODE_FONT = brotli.MODE_FONT
        Decompressor = brotli.Decompressor

        @staticmethod
        def compress(data, mode=brotli.MODE_GENERIC):
            return brotli.compress(data, mode=mode, quality=quality)

        decompress = staticmethod(brotli.decompress)

    woff2.brotli = BrotliAtQuality


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mincho", type=Path, required=True)
    parser.add_argument("--gothic", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--quality", type=int, choices=range(1, 12), default=5)
    args = parser.parse_args()
    set_compression_quality(args.quality)
    written = [
        *export(args.mincho, args.out, "mincho"),
        *export(args.gothic, args.out, "gothic"),
    ]
    for path in written:
        print(path, path.stat().st_size)


if __name__ == "__main__":
    main()
