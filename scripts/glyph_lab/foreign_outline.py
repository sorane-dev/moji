"""Test the image-only CLI on three independent Japanese font families.

Use exactly the same previously reserved characters for all six fonts.
Models are kept frozen, and see PNGs only. The benchmark reads the font's
outlines for geometric assessment after the specimen has been written.
"""

import argparse
import tempfile
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
import torch
from comparison import read
from continuum_data import EXTERNAL
from grid_data import UNTOUCHED
from metrics import save_json
from natural import FAMILIES
from outline import set_origin
from PIL import Image
from prepare import digest, render, split
from quality import SIZES, compare
from scale_collect import PANELS
from scale_data import INTERMEDIATE
from specimen import SINGLE_FINE, build
from vector_distance import aggregate, review

STYLES = ("mincho", "gothic")
PROFILES = {
    "confidence": (256,),
    "fine1": (512,),
    "fine5": (*SIZES, 512),
    "native13": PANELS,
    "series13": PANELS,
    "fusion1": (512,),
    "noto1": (512,),
    "auto1": (512,),
    "kanji1": (512,),
    "cff1": (512,),
}
SINGLES = SINGLE_FINE
GRIDS = {
    "primary": SIZES,
    "panels": PANELS,
    "transfer": INTERMEDIATE,
    "unseen": UNTOUCHED,
    "external": EXTERNAL,
}
STRIDE = 4


def source(root, family, style, stratum):
    desc = read(root / family / "test/manifest.json")
    items = desc["rows"]
    if (
        len(items) != 768
        or items != read(root / "noto/test/manifest.json")["rows"]
        or any(split(r["radical"]) != "test" for r in items)
    ):
        raise ValueError("unpaired test characters")
    p = FAMILIES[family][STYLES.index(style)]
    if digest(p) != desc["sources"][str(p)]:
        raise ValueError("font revision changed")
    face = ft.Face(str(p), index=0)
    rows = items[stratum::STRIDE]
    gids = [face.get_char_index(r["codepoint"]) for r in rows]
    if not all(gids) or len(set(gids)) != len(gids):
        raise ValueError("invalid source glyph")
    return p, face, gids, [r["id"] for r in rows]


def masks(face, gids, s):
    overflow = []
    set_origin(face, s)
    raw = np.stack([render(face, g, s, overflow) for g in gids])
    return raw, [gids.index(g) + 1 for g in overflow]


def photos(folder, mode, names, inputs):
    result = []
    for j, name in enumerate(names):
        p = folder / name
        if mode in SINGLES:
            p = p.with_suffix(".png")
        else:
            p.mkdir()
        for s, tiles in inputs.items():
            Image.fromarray(255 - tiles[j]).save(
                p if mode in SINGLES else p / f"{s}.png", compress_level=1
            )
        result.append(p)
    return result


def run(root, runtime, family, style, mode, stratum):
    start = monotonic()
    path, source_face, gids, names = source(root, family, style, stratum)
    dest = root / "foreign" / family / style / str(stratum)
    dest.mkdir(parents=True, exist_ok=True)
    save = dest / mode
    with tempfile.TemporaryDirectory() as tmp:
        input_tiles = {s: masks(source_face, gids, s)[0] for s in PROFILES[mode]}
        files = photos(Path(tmp), mode, names, input_tiles)
        build(runtime, mode, files, save, requests=0 if mode == "confidence" else None)
    meta = read(save / "manifest.json")
    font = save / "local-preview.otf"
    if (
        meta["sha256"] != digest(font)
        or len(meta["rows"]) != len(gids)
        or any(set(map(int, r["sha256"])) != set(input_tiles) for r in meta["rows"])
    ):
        raise ValueError("unexpected inference inputs")
    face = ft.Face(str(font))
    target = [face.get_char_index(i + 0xF0000) for i in range(len(names))]
    report = {}
    misses = {}
    for s in (*PANELS, *INTERMEDIATE, *UNTOUCHED, *EXTERNAL):
        a, clipped = masks(source_face, gids, s)
        b, out = masks(face, target, s)
        data = compare({s: a}, {s: b}, {s: out}, names)
        report[str(s)] = {**data["sizes"][str(s)], "source_clipped": clipped}
        misses[s] = {
            r["id"]
            for i, r in enumerate(data["rows"], 1)
            if not r["pass"] or i in clipped
        }
    groups = {
        k: sorted(set.union(*(misses[s] for s in sizes))) for k, sizes in GRIDS.items()
    }
    counts = {k: len(gids) - len(v) for k, v in groups.items()}
    vectors = review(path, gids, font, names)
    geom = aggregate(vectors)
    save_json(save / "geometry.json", vectors)
    save_json(
        save / "audit.json",
        {
            "source": digest(path),
            "index": 0,
            "upem": source_face.units_per_EM,
            "font": digest(font),
            "model": meta["model"],
            "family": family,
            "style": style,
            "profile": mode,
            "inputs": list(input_tiles),
            "ids": names,
            "grids": GRIDS,
            "sizes": report,
            "misses": groups,
            "pass": counts,
            "geometry": geom,
        },
    )
    print(
        family,
        style,
        mode,
        counts,
        round(geom["mean"]["mean"], 5),
        round(geom["vector_iou"]["mean"], 6),
        round(monotonic() - start, 2),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("runtime", type=Path)
    p.add_argument("--families", nargs="+", choices=FAMILIES, default=list(FAMILIES))
    p.add_argument("--styles", nargs="+", choices=STYLES, default=STYLES)
    p.add_argument(
        "--profiles",
        nargs="+",
        choices=PROFILES,
        default=("confidence", "fine1", "fine5", "native13"),
    )
    p.add_argument("--stratum", type=int, choices=range(STRIDE), default=0)
    a = p.parse_args()
    torch.set_num_threads(1)
    for family in a.families:
        for style in a.styles:
            for mode in a.profiles:
                run(a.root, a.runtime, family, style, mode, a.stratum)
