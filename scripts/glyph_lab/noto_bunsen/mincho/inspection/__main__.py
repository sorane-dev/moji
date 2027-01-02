"""Build the IPAmj / Bunsen KAGE / Bunsen Mincho OFL inspection site data."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTCollection
from noto_parts import check, sha

from ... import plates, supplements
from .. import build
from . import catalog, quality, sheets

KAGE = "83a9806353ad03e9ad86c09c1d7a8d817b7ff4d1390acd7a5041f14ba856cb5c"


def comparison(folder, ipa, kage, admin):
    qa = json.loads((folder / "QA.json").read_text(encoding="utf8"))
    font = folder / build.FONT
    check(sha(font) == qa["sha256"], "Unexpected Bunsen Mincho OFL")
    for line in (folder / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines():
        expected, name = line.split("  ", 1)
        file = folder / name
        check(
            file.resolve().is_relative_to(folder.resolve()) and sha(file) == expected,
            "Changed " + name,
        )
    check(sha(ipa) == plates.IPA, "Expected IPAmj 006.01")
    check(sha(kage) == KAGE, "Expected Bunsen KAGE Mincho 0.14.0")
    check(
        sha(admin) == supplements.DIGESTS[supplements.ADMIN],
        "Expected Add Character 2026-08-18",
    )
    faces = {"ipa": (ipa, 0, plates.IPA)}
    with TTCollection(font, lazy=True) as collection:
        count = len(collection.fonts)
    check(count in (2, 3), "Unknown collection")
    for index, suffix in enumerate(("m", "g", "x")):
        faces["k" + suffix] = (kage, index, KAGE)
        if index < count:
            faces["o" + ("n" if index == 2 else suffix)] = (font, index, qa["sha256"])
    faces["ac"] = (admin, 0, supplements.DIGESTS[supplements.ADMIN])
    return faces


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "inventory", "ipa", "kage", "inputs", "dest"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument(
        "--baseline", type=Path, help="Earlier OFL Regular OTC with stable core slots"
    )
    parser.add_argument(
        "--previous",
        type=Path,
        help="Regular OTC used in the last visual review, even if the version string is unchanged",
    )
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument(
        "--scan-only",
        action="store_true",
        help="Write only the figure-by-figure TSV and quality.js",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Recompute all quality measures, bypassing the measurement cache",
    )
    args = parser.parse_args()
    check(args.jobs >= 1, "Need at least one worker")
    check(not args.dest.exists(), "Choose a new data directory")
    faces = comparison(
        args.folder, args.ipa, args.kage, args.inputs / supplements.ADMIN
    )
    args.dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.dest.parent) as temp:
        out = Path(temp) / "site"
        cache = args.cache or Path(temp) / "cache"
        if args.scan_only:
            out.mkdir()
        else:
            meta = sheets.render(faces, cache, out, args.jobs)
            catalog.create(
                faces,
                args.folder,
                args.inventory,
                out,
                meta,
                args.inputs / "IVD_Sequences.txt",
            )
        quality.create(
            faces,
            args.inventory,
            out,
            args.jobs,
            None if args.fresh else args.cache,
            args.baseline,
            args.previous,
            previous_art=not args.scan_only,
        )
        out.rename(args.dest)


if __name__ == "__main__":
    main()
