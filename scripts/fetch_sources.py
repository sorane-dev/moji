#!/usr/bin/env python3
"""Fetch the original files pinned in the moji source catalog."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen


CATALOG = Path(__file__).resolve().parents[1] / "data" / "sources.json"
BLOCK_SIZE = 1024 * 1024


def verify(path, artifact):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(BLOCK_SIZE), b""):
            digest.update(block)
    if path.stat().st_size != artifact["bytes"] or digest.hexdigest() != artifact["sha256"]:
        raise ValueError(f"{path}: size or SHA-256 differs from the catalog")


def acquire(destination, artifact, check_only):
    if check_only or destination.exists():
        verify(destination, artifact)
        return "verified"

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as directory:
        temporary = Path(directory) / "download"
        request = Request(artifact["url"], headers={"User-Agent": "moji (+https://github.com/sorane-dev/moji)"})
        with urlopen(request, timeout=60) as response, temporary.open("wb") as output:
            remaining = artifact["bytes"]
            for block in iter(lambda: response.read(BLOCK_SIZE), b""):
                remaining -= len(block)
                if remaining < 0:
                    raise ValueError(f"{artifact['url']}: download exceeds the catalog size")
                output.write(block)
        verify(temporary, artifact)
        temporary.replace(destination)
    return "downloaded and verified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="directory for the original files")
    parser.add_argument("--check", action="store_true", help="verify local files without contacting upstream")
    parser.add_argument("sources", nargs="*", help="source IDs (default: all fixed sources)")
    args = parser.parse_args()

    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    if catalog["schema_version"] != 1:
        parser.error("unsupported source catalog version")
    by_id = {entry["id"]: entry for entry in catalog["sources"]}
    if len(by_id) != len(catalog["sources"]):
        parser.error("duplicate source IDs in catalog")
    selected = args.sources or [source_id for source_id, entry in by_id.items() if entry["acquisition"] == "fixed"]
    for source_id in selected:
        if source_id not in by_id:
            parser.error(f"unknown source: {source_id}")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", source_id):
            parser.error(f"invalid source ID: {source_id}")
        names = set()
        for artifact in by_id[source_id]["artifacts"]:
            name = artifact["name"]
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) or name in names:
                parser.error(f"invalid or duplicate artifact name: {source_id}/{name}")
            names.add(name)
            destination = args.out / source_id / name
            result = acquire(destination, artifact, args.check)
            print(f"{source_id}/{name}: {result}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f"fetch_sources: {error}")
