"""Build deterministic raster pairs. Run from the repository root."""

import argparse
import ctypes
import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path

import freetype as ft
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from gj_cursive import RECORDED, VISUAL

SIZE = 128
SOURCES = ROOT / "work/type-lab/sources"
CATALOG = ROOT / "crates/moji-kage-editor/public/gj-catalog.json"


def split(radical):
    return {0: "test", 1: "validation"}.get(radical % 10, "train")


def render(face, gid, size=SIZE, overflow=None):
    """Use one common ideographic em box, independent of hhea line spacing."""
    if not gid:
        raise ValueError("missing glyph")
    face.set_pixel_sizes(0, size)
    face.load_glyph(
        gid, ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_RENDER
    )
    glyph = face.glyph
    x, y = glyph.bitmap_left, round(0.88 * size) - glyph.bitmap_top
    b = glyph.bitmap
    if not b.width or b.pitch != b.width:
        raise ValueError("empty or unsupported bitmap")
    raw = ctypes.string_at(b._FT_Bitmap.buffer, b.pitch * b.rows)
    ink = np.frombuffer(raw, dtype=np.uint8).reshape(b.rows, b.width)
    if min(x, y) < 0 or x + b.width > size or y + b.rows > size:
        if overflow is None:
            raise ValueError("ink outside em")
        cropped = ink[max(-y, 0) : size - y, max(-x, 0) : size - x]
        if cropped.sum() < ink.sum():
            overflow.append(gid)
        ink = cropped
        x, y = max(x, 0), max(y, 0)
    out = np.zeros((size, size), np.uint8)
    out[y : y + ink.shape[0], x : x + ink.shape[1]] = ink
    return out


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(out, rows, views, sources):
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("empty or duplicate glyphs")
    out.mkdir(parents=True, exist_ok=True)
    for name, image in views.items():
        image = np.asarray(image)
        if image.shape != (len(rows), SIZE, SIZE) or image.dtype != np.uint8:
            raise ValueError(name)
        image.tofile(out / f"{name}.raw")
    manifest = {
        "rows": rows,
        "size": SIZE,
        "sources": {str(p): digest(p) for p in sources},
        "masks": {k: digest(out / f"{k}.raw") for k in views},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(out, len(rows), flush=True)


def noto(args):
    paths = [args.fonts / f"Noto{style}CJK-Regular.ttc" for style in ("Serif", "Sans")]
    faces = [ft.Face(str(p), index=0) for p in paths]
    if not all(f.family_name.endswith(b" JP") for f in faces):
        raise ValueError("expected Japanese faces")
    radicals = {
        int(c, 16): int(r)
        for c, r in (line.split() for line in args.radicals.read_text().splitlines())
    }
    codes = [cp for cp in sorted(radicals) if 0x3400 <= cp <= 0x9FFF]
    random.Random(133).shuffle(codes)
    seen = [set(), set()]
    for part, count in [
        ("validation", args.eval_size),
        ("test", args.eval_size),
        ("train", args.train_size),
    ]:
        rows, src, dst = [], [], []
        for cp in codes:
            if split(radicals[cp]) != part:
                continue
            gids = [f.get_char_index(cp) for f in faces]
            if not all(gids):
                continue
            try:
                pair = [render(f, g) for f, g in zip(faces, gids)]
            except ValueError:
                continue
            hashes = [hashlib.sha256(a).digest() for a in pair]
            if any(h in s for h, s in zip(hashes, seen)):
                continue
            for h, s in zip(hashes, seen):
                s.add(h)
            rows.append(
                {
                    "id": f"U+{cp:04X}",
                    "codepoint": cp,
                    "radical": radicals[cp],
                    "gids": gids,
                }
            )
            src.append(pair[0])
            dst.append(pair[1])
            if len(rows) == count:
                break
        if len(rows) != count:
            raise ValueError(f"only {len(rows)} eligible {part} pairs")
        save(
            args.out / "noto" / part,
            rows,
            {"src": src, "dst": dst},
            paths + [args.radicals],
        )


def paired(args, rows, font, deps, out, source):
    rows = sorted(rows, key=lambda r: r["id"])
    glyphs = {r["id"]: [r["kage"]] for r in rows}
    batch = {
        "dependencies": deps,
        "glyphs": glyphs,
        "sizes": [SIZE],
        "styles": [["mincho", 400], ["gothic", 400]],
    }
    raw = subprocess.check_output(
        [args.renderer, font], input=json.dumps(batch).encode()
    )
    masks = np.frombuffer(raw, np.uint8).reshape(len(rows), 3, SIZE, SIZE)
    if np.any(masks.max(axis=(2, 3)) == 0):
        raise ValueError("blank glyph")
    views = {k: masks[:, i] for i, k in enumerate(("ref", "src", "dst"))}
    save(
        out,
        [{k: v for k, v in r.items() if k != "kage"} for r in rows],
        views,
        [
            source,
            font,
            args.renderer,
            ROOT / "presets/mincho-v10-bunsen.json",
            ROOT / "presets/gothic-v7-bunsen.json",
        ],
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("tasks", nargs="+", choices=["noto", "mj", "gj"])
    p.add_argument("--train-size", type=int, default=16384)
    p.add_argument("--eval-size", type=int, default=512)
    p.add_argument("--fonts", type=Path, default=SOURCES / "fonts")
    p.add_argument(
        "--ipamj", type=Path, default=SOURCES / "ipamj-reference-font/ipamjm.ttf"
    )
    p.add_argument(
        "--acgjm",
        type=Path,
        default=Path.home() / ".local/share/ibisOffice/fonts/ACGJMincho/acgjm.ttf",
    )
    p.add_argument(
        "--renderer",
        type=Path,
        default=ROOT / "target/release/examples/gj_grass_render",
    )
    p.add_argument(
        "--radicals", type=Path, default=ROOT / "work/issue-133/inverse/radicals.tsv"
    )
    p.add_argument(
        "--split",
        type=Path,
        default=ROOT / "work/issue-133/inverse/paired-v1/frozen-split.json",
    )
    args = p.parse_args()
    if "noto" in args.tasks:
        noto(args)
    if "mj" in args.tasks:
        for part, rows in json.loads(args.split.read_text())["splits"].items():
            if not all(split(r["radical"]) == part for r in rows):
                raise ValueError("expected radical split")
            paired(args, rows, args.ipamj, {}, args.out / "mj" / part, args.split)
    if "gj" in args.tasks:
        j = json.loads(CATALOG.read_text())
        rows = [
            {
                "id": r["figure_name"].lower(),
                "kage": r["kage"],
                "cursive": int(r["figure_name"][2:]) in (RECORDED | VISUAL),
            }
            for r in j["items"]
        ]
        paired(args, rows, args.acgjm, j["dependencies"], args.out / "gj", CATALOG)


if __name__ == "__main__":
    main()
