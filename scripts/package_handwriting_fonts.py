#!/usr/bin/env python3
"""Package original font bytes for browser-local handwriting search."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile


# Cloudflare Workers Static Assets accepts individual files up to 25 MiB.
PART_SIZE = 20 * 1024 * 1024
FONT_ARCHIVES = (
    ("ipamj-reference-font/ipamjm00601.zip", "ipamjm.ttf", "IPA_Font_License_Agreement_v1.0.txt"),
    ("gj-reference-font/acgjm-20260818.zip", "acgjm.ttf", "OFL.txt"),
)


def package_font(archive, font, license_name, output):
    with ZipFile(archive) as source, tempfile.TemporaryFile() as compressed:
        files = {Path(name).name: name for name in source.namelist()}
        (output / license_name).write_bytes(source.read(files[license_name]))
        with source.open(files[font]) as original, gzip.GzipFile(
            fileobj=compressed, mode="wb", filename="", compresslevel=6, mtime=0
        ) as gzip_file:
            shutil.copyfileobj(original, gzip_file)
        compressed.seek(0)
        parts = []
        for number, block in enumerate(iter(lambda: compressed.read(PART_SIZE), b"")):
            part = f"{font}.{number}.gz"
            (output / part).write_bytes(block)
            parts.append(part)
    return parts, hashlib.sha256(archive.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    bundles = [package_font(args.originals / archive, font, license_name, args.output)
               for archive, font, license_name in FONT_ARCHIVES]
    engine = args.output.parent / "figures_engine_bg.wasm"
    digests = [hashlib.sha256(engine.read_bytes()).hexdigest(), *(digest for _, digest in bundles)]
    manifest = {
        "revision": hashlib.sha256("".join(digests).encode("ascii")).hexdigest(),
        "fonts": [parts for parts, _ in bundles],
    }
    (args.output / "parts.json").write_text(json.dumps(manifest) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
