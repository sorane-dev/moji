"""Verify all training roots before launching the high-resolution experiments."""

import argparse
import hashlib
import json
from pathlib import Path

from highres import images
from prepare import CATALOG, digest, split


def check(root):
    seen = {}
    for part in ["train", "validation", "test"]:
        folder = root / part
        meta = json.loads((folder / "manifest.json").read_text())
        for source, expected in meta["sources"].items():
            if digest(Path(source)) != expected:
                raise ValueError(f"changed source {source}")
        rows = meta["rows"]
        definitions = json.loads((root / f"{part}.json").read_text())
        for row, definition in zip(rows, definitions, strict=True):
            if (
                row != {k: v for k, v in definition.items() if k != "kage"}
                or split(row["radical"]) != part
            ):
                raise ValueError("wrong row ordering or split")
            for key in ("id", "codepoint", "source", "kage"):
                fingerprint = (key, definition[key])
                if fingerprint in seen:
                    raise ValueError(
                        f"duplicate {key} in {part} and {seen[fingerprint]}"
                    )
                seen[fingerprint] = part
        for side in (128, 256):
            for view in ("ref", "src", "dst"):
                data = images(folder, view, side)
                for tile in data:
                    fingerprint = (view, side, hashlib.sha256(tile).digest())
                    if fingerprint in seen:
                        raise ValueError(
                            f"identical {side}px {view} masks between {part} and {seen[fingerprint]}"
                        )
                    seen[fingerprint] = part
            if part == "train":
                mask = json.loads((folder / f"fragile{side}.json").read_text())
                if (
                    mask["teacher"] != meta["masks"][f"dst{side}.raw"]
                    or digest(folder / f"fragile{side}.raw") != mask["hash"]
                ):
                    raise ValueError("stale structure weights")
        print(part, len(rows), "verified", flush=True)
    if (root / "gj/manifest.json").exists():
        gj = json.loads((root / "gj/manifest.json").read_text())
        catalog = json.loads(CATALOG.read_text())
        if sorted(r["figure_name"].lower() for r in catalog["items"]) != [
            r["id"] for r in gj["rows"]
        ]:
            raise ValueError("changed GJ catalogue order")
        for source, expected in gj["sources"].items():
            if digest(Path(source)) != expected:
                raise ValueError("changed GJ renderer or source")
        for name, expected in gj["masks"].items():
            if digest(root / "gj" / name) != expected:
                raise ValueError("changed GJ mask")
        print("gj", len(gj["rows"]), "verified", flush=True)


def check_natural(root, families):
    seen = {}
    expected = {}
    for family in ["", *families]:
        for part in ["train", "validation", "test"]:
            folder = root / family / part
            meta = json.loads((folder / "manifest.json").read_text())
            for source, value in meta["sources"].items():
                if digest(Path(source)) != value:
                    raise ValueError(f"changed source {source}")
            rows = meta["rows"]
            for r in rows:
                cp = r["codepoint"]
                if split(r["radical"]) != part or seen.setdefault(cp, part) != part:
                    raise ValueError("overlapping characters")
            if not family:
                continue
            if meta["font_pair"] != family:
                raise ValueError("wrong font")
            if part != "train" and expected.setdefault(part, rows) != rows:
                raise ValueError("external families must share the evaluation sample")
            if len({row["id"] for row in rows}) != len(rows):
                raise ValueError("duplicate character")
            for side in (128, 256):
                for view in ("src", "dst"):
                    tiles = images(folder, view, side)
                    for tile in tiles:
                        key = (family, view, side, hashlib.sha256(tile).digest())
                        if key in seen:
                            raise ValueError("repeated mask")
                        seen[key] = part
            print(family, part, len(rows), "verified", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--natural", nargs="+", choices=["noto", "ipa", "biz"])
    a = p.parse_args()
    if a.natural:
        check_natural(a.root, a.natural)
    else:
        check(a.root)
