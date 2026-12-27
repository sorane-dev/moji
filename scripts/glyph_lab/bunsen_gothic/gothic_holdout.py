"""Reserve extra Japanese Noto test characters disjoint from all six original splits."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

import freetype as ft

if __package__:
    from . import gothic_data as pairs
    from .gothic_train import masks, read_split
else:
    import gothic_data as pairs
    from gothic_train import masks, read_split


def exclude(data):
    """Exclude original glyphs even when a Unicode alias or a raster is repeated."""
    ids = set()
    text = set()
    seen = set()
    for split in pairs.PARTS:
        for part in (split, "noto-" + split):
            rows = read_split(data, part)
            ids.update(r["id"] for r in rows)
            text.update(pairs.normal(r["cp"]) for r in rows)
            for filename in ("input.raw", "target.raw", "mj.raw"):
                seen.update(
                    hashlib.sha256(x).digest() for x in masks(data / part / filename)
                )
    return ids, text, seen


def eligible(rows, ids, text):
    return [
        r
        for r in rows
        if r["id"] not in ids
        and pairs.normal(r["cp"]) not in text
        and pairs.split(r["radical"]) == "test"
    ]


def prepare(args):
    manifest = args.data / "manifest.json"
    original = pairs.digest(manifest)
    info = json.loads(manifest.read_text())
    paths = {
        "classes": args.proto / "classification.json",
        "radicals": args.radicals,
        "mj": args.proto / "sources/ipamj/ipamjm.ttf",
        "base": args.base_manifest,
        "regressions": pairs.CASES,
        "serif": args.noto[0],
        "sans": args.noto[1],
    }

    def verify():
        if (
            original != pairs.digest(manifest)
            or list(ft.version()) != info["freetype"]
            or any(pairs.digest(v) != info["sources"][k] for k, v in paths.items())
        ):
            raise ValueError("Sources or rasterizer differ from the original partition")

    verify()
    ids, text, seen = exclude(args.data)
    radicals = {
        int(cp, 16): int(v)
        for cp, v in (s.split() for s in paths["radicals"].read_text().splitlines())
    }
    classes = json.loads(paths["classes"].read_text())["rows"]
    training = {r["codepoint"] for r in json.loads(paths["base"].read_text())["rows"]}
    pool = pairs.noto_pool(classes, radicals, training)
    records = eligible(pool["test"], ids, text)
    faces = (
        ft.Face(str(paths["mj"])),
        pairs.noto_face(paths["serif"], "Serif"),
        pairs.noto_face(paths["sans"], "Sans"),
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        build = Path(tmp) / "holdout"
        build.mkdir()
        key = "noto-test"
        spec = pairs.save_pairs(
            build / key, pairs.noto_images(records, args.count, faces, seen)
        )
        pairs.save(
            build / "manifest.json",
            {
                "size": 256,
                "freetype": ft.version(),
                "sources": info["sources"],
                "excluded_manifest": original,
                "sets": {key: spec},
            },
        )
        rows = read_split(build, key)
        if (
            len(rows) != args.count
            or len({r["id"] for r in rows}) != len(rows)
            or eligible(rows, ids, text) != rows
        ):
            raise ValueError("Repeated or incomplete additional test set")
        verify()
        if args.out.exists():
            raise ValueError("Use a new output folder")
        build.rename(args.out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--proto", type=Path, default=pairs.ROOT)
    for k in ("data", "out", "radicals", "base-manifest"):
        p.add_argument("--" + k, type=Path, required=True)
    p.add_argument(
        "--noto", nargs=2, type=Path, required=True, metavar=("SERIF", "SANS")
    )
    p.add_argument("--count", default=1536, type=int)
    args = p.parse_args()
    if args.out.exists() or args.count < 1:
        p.error("Use a fresh output and positive sample count")
    prepare(args)


if __name__ == "__main__":
    main()
