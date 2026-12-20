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


def sha256_hex(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(BLOCK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(path, artifact):
    if path.stat().st_size != artifact["bytes"] or sha256_hex(path) != artifact["sha256"]:
        raise ValueError(f"{path}: size or SHA-256 differs from the catalog")


def acquire(destination, artifact, check_only, allow_rolling=False):
    if check_only or destination.exists():
        try:
            verify(destination, artifact)
            return "verified"
        except ValueError:
            if allow_rolling and not check_only and destination.stat().st_size > 0:
                return "kept rolling copy"
            raise

    if not artifact.get("url"):
        raise ValueError(
            f"{destination}: manual source missing (place the original file at this path and re-run with --check)"
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as directory:
        temporary = Path(directory) / "download"
        request = Request(artifact["url"], headers={"User-Agent": "moji (+https://github.com/sorane-dev/moji)"})
        max_bytes = max(artifact["bytes"] * 4, 512 * 1024 * 1024) if allow_rolling else artifact["bytes"]
        timeout = 180 if allow_rolling else 60
        written = 0
        with urlopen(request, timeout=timeout) as response, temporary.open("wb") as output:
            for block in iter(lambda: response.read(BLOCK_SIZE), b""):
                written += len(block)
                if written > max_bytes:
                    raise ValueError(f"{artifact['url']}: download exceeds the catalog size")
                output.write(block)
        if written == 0:
            raise ValueError(f"{artifact['url']}: downloaded empty file")
        if allow_rolling and artifact["name"].endswith(".gz"):
            with temporary.open("rb") as check_fh:
                if check_fh.read(2) != b"\x1f\x8b":
                    raise ValueError(f"{artifact['url']}: expected gzip archive")
        try:
            verify(temporary, artifact)
            status = "downloaded and verified"
        except ValueError:
            if not allow_rolling:
                raise
            status = f"downloaded rolling snapshot (sha256={sha256_hex(temporary)[:12]})"
        temporary.replace(destination)
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="directory for the original files")
    parser.add_argument("--check", action="store_true", help="verify local files without contacting upstream")
    parser.add_argument(
        "--allow-rolling",
        action="store_true",
        help="allow size/SHA-256 drift for sources marked acquisition=rolling",
    )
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
        entry = by_id[source_id]
        allow_rolling = args.allow_rolling and entry["acquisition"] == "rolling"
        names = set()
        for artifact in entry["artifacts"]:
            name = artifact["name"]
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) or name in names:
                parser.error(f"invalid or duplicate artifact name: {source_id}/{name}")
            names.add(name)
            destination = args.out / source_id / name
            result = acquire(destination, artifact, args.check, allow_rolling=allow_rolling)
            print(f"{source_id}/{name}: {result}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f"fetch_sources: {error}")
