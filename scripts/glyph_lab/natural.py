"""Independent, paired font benchmark. Never use the evaluation characters to train.

The three families share the same evaluation codepoints. A different font of a
character is never moved from validation or test to training.
"""

import argparse
import hashlib
import json
import random
from pathlib import Path

import freetype as ft
import numpy as np
from metrics import save_json
from outline import set_origin
from prepare import ROOT, SOURCES, digest, render, split

FAMILIES = {
    "noto": [
        SOURCES / f"fonts/Noto{name}CJK-Regular.ttc" for name in ("Serif", "Sans")
    ],
    "biz": [
        SOURCES / f"fonts/bizud{name.lower()}/BIZUD{name}-Regular.ttf"
        for name in ("Mincho", "Gothic")
    ],
    "ipa": [SOURCES / f"ipaex/ipaex{suffix}.ttf" for suffix in ("m", "g")],
}
SIDES = (128, 256)


def raster(face, gid, s):
    set_origin(face, s)
    # Control-point bounds on CFF curves can extend beyond the em. The drawn
    # curve often doesn't. Reject actual ink loss only.
    outside = []
    tile = render(face, gid, s, outside)
    if outside:
        raise ValueError("ink would be clipped")
    return tile


def eligible(views, cp):
    gids = [font.get_char_index(cp) for font in views]
    if not all(gids):
        return None
    try:
        return {
            s: tuple(raster(font, g, s) for font, g in zip(views, gids, strict=True))
            for s in SIDES
        }
    except ValueError:
        return None


def previous(root, legacy, parents):
    seen = set()
    for part in ("validation", "test"):
        for domain in ("mj", "noto"):
            rows = json.loads((legacy / domain / part / "manifest.json").read_text())[
                "rows"
            ]
            seen.update(r["codepoint"] for r in rows)
        seen.update(
            r["codepoint"] for r in json.loads((root / f"{part}.json").read_text())
        )
    if parents:
        for rows in json.loads(parents.read_text())["splits"].values():
            seen.update(r["codepoint"] for r in rows)
    return seen


def write(path, rows, items, family):
    path.mkdir(exist_ok=True, parents=True)
    hashes = {}
    for side in SIDES:
        for i, v in enumerate(("src", "dst")):
            file = path / f"{v}{side}.raw"
            with file.open("wb") as sink:
                for item in items:
                    sink.write(item[side][i])
            hashes[file.name] = digest(file)
    src, dst = FAMILIES[family]
    save_json(
        path / "manifest.json",
        {
            "rows": rows,
            "masks": hashes,
            "sources": {str(p): digest(p) for p in [src, dst]},
            "font_pair": family,
        },
    )
    print(path, len(rows), flush=True)


def reserve(faces, cp, seen):
    pairs = {family: eligible(views, cp) for family, views in faces.items()}
    if any(v is None for v in pairs.values()):
        return None
    keys = [
        (family, view, hashlib.sha256(tile).digest())
        for family, pair in pairs.items()
        for view, tile in enumerate(pair[128])
    ]
    if any(k in seen for k in keys):
        return None
    seen.update(keys)
    return pairs


def build(a):
    rad = {
        int(cp, 16): int(r)
        for cp, r in (s.split() for s in a.radicals.read_text().splitlines())
    }
    faces = {
        family: [ft.Face(str(p), index=0) for p in files]
        for family, files in FAMILIES.items()
    }
    if not all(face.family_name.endswith(b" JP") for face in faces["noto"]):
        raise ValueError("unexpected face order")
    excluded = previous(a.root, a.previous, a.parents)
    seen = set()
    # Reserve evaluation masks before constructing the training set.
    for part, count, seed in (("validation", 224, 237), ("test", 768, 238)):
        candidates = [
            cp
            for cp in sorted(rad)
            if cp not in excluded and 0x3400 <= cp <= 0x9FFF and split(rad[cp]) == part
        ]
        random.Random(seed).shuffle(candidates)
        rows = []
        items = {k: [] for k in faces}
        for cp in candidates:
            pairs = reserve(faces, cp, seen)
            if pairs is None:
                continue
            rows.append({"id": f"U+{cp:04X}", "radical": rad[cp], "codepoint": cp})
            for key in faces:
                items[key].append(pairs[key])
            if len(rows) == count:
                break
        if len(rows) != count:
            raise ValueError(f"only {len(rows)} eligible {part} pairs")
        for k in faces:
            write(a.root / k / part, rows, items[k], k)
        del items
    for family in a.train:
        # Start from the same Noto training characters as v1. Add other training
        # radicals only when those characters are unavailable or outside the em.
        old = json.loads((a.previous / "noto/train/manifest.json").read_text())["rows"]
        source = [r["codepoint"] for r in old]
        used = set(source)
        rest = [
            cp
            for cp in sorted(rad)
            if cp not in used and 0x3400 <= cp <= 0x9FFF and split(rad[cp]) == "train"
        ]
        random.Random(239).shuffle(rest)
        rows = []
        items = []
        count = 16384 if family == "noto" else 7168
        for cp in source + rest:
            if split(rad[cp]) != "train":
                raise ValueError("mixed partition")
            pair = reserve({family: faces[family]}, cp, seen)
            if pair is None:
                continue
            rows.append({"id": f"U+{cp:04X}", "radical": rad[cp], "codepoint": cp})
            items.append(pair[family])
            if len(rows) == count:
                break
        if len(rows) != count:
            raise ValueError(f"only {len(rows)} eligible {family} pairs")
        write(a.root / family / "train", rows, items, family)
        del items


def reference(path, meta, sizes):
    src, dst = FAMILIES[meta["font_pair"]]
    if meta["sources"] != {str(p): digest(p) for p in [src, dst]}:
        raise ValueError("changed font")
    face = ft.Face(str(dst), index=0)
    gids = [face.get_char_index(row["codepoint"]) for row in meta["rows"]]
    refs, over = {}, {}
    for size in sizes:
        outside = []
        set_origin(face, size)
        refs[size] = np.stack([render(face, gid, size, outside) for gid in gids])
        over[size] = [gids.index(gid) + 1 for gid in outside]
        if (
            size in SIDES
            and hashlib.sha256(refs[size]).hexdigest()
            != meta["masks"][f"dst{size}.raw"]
        ):
            raise ValueError(f"inconsistent {path} teacher rendering")
    return [row["id"] for row in meta["rows"]], refs, over


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--previous", type=Path, default=ROOT / "work/issue-133/lab")
    p.add_argument("--parents", type=Path)
    p.add_argument(
        "--radicals", type=Path, default=ROOT / "work/issue-133/inverse/radicals.tsv"
    )
    p.add_argument("--train", nargs="*", choices=FAMILIES, default=["noto"])
    build(p.parse_args())
