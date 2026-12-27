#!/usr/bin/env python3
"""Prepare IPAex Mincho -> IPAex Gothic paired training data and fine-tune quad model on CPU."""

import json
import subprocess
import time
from pathlib import Path

import freetype as ft
import numpy as np

ROOT = Path("work/bunsen-gothic-proto")
IPAEXM = ROOT / "sources/ipaex/IPAexfont00401/ipaexm.ttf"
IPAEXG = ROOT / "sources/ipaex/IPAexfont00401/ipaexg.ttf"
BASE_CKPT = ROOT / "sources/models/Bunsen-Models-v0.10.0/lab2/quad/epoch-012.bpk"
GLYPH_TRANSFER = Path("target/release/examples/glyph_transfer")


def render_256(face, gid):
    face.set_pixel_sizes(256, 256)
    face.load_glyph(gid, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
    slot = face.glyph
    bm = slot.bitmap
    arr = np.zeros((256, 256), dtype=np.uint8)
    if bm.width == 0 or bm.rows == 0:
        return arr
    src = np.array(bm.buffer, dtype=np.uint8).reshape(bm.rows, bm.width)
    asc = int(round(face.size.ascender / 64.0))
    x0 = slot.bitmap_left
    y0 = asc - slot.bitmap_top
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    w = min(bm.width - sx0, 256 - dx0)
    h = min(bm.rows - sy0, 256 - dy0)
    if w > 0 and h > 0:
        arr[dy0 : dy0 + h, dx0 : dx0 + w] = src[sy0 : sy0 + h, sx0 : sx0 + w]
    return arr


def main():
    cls_data = json.loads((ROOT / "classification.json").read_text())
    # Exclude Tier 1 test kanji used in run_prototype.py
    held_out = set("永国文選漢字明朝高橋渡辺崎龍")
    pairs = []
    for r in cls_data["rows"]:
        if r["tier"] == "tier1_ipaex_kanji":
            cp = r["seq"][0]
            if chr(cp) not in held_out:
                pairs.append((cp, r["exg_gid"]))

    # Take deterministic subset of 1024 kanji
    rng = np.random.default_rng(42)
    idx = rng.choice(len(pairs), size=min(1024, len(pairs)), replace=False)
    chosen = [pairs[i] for i in idx]

    exm_face = ft.Face(str(IPAEXM))
    exg_face = ft.Face(str(IPAEXG))
    src_list, dst_list = [], []
    for cp, exg_gid in chosen:
        exm_gid = exm_face.get_char_index(cp)
        if not exm_gid:
            continue
        src_list.append(render_256(exm_face, exm_gid))
        dst_list.append(render_256(exg_face, exg_gid))

    train_dir = ROOT / "ipaex_train_1k"
    train_dir.mkdir(exist_ok=True)
    np.stack(src_list).tofile(train_dir / "src.raw")
    np.stack(dst_list).tofile(train_dir / "dst.raw")
    print(f"Prepared {len(src_list)} IPAexM->IPAexG pairs")

    t0 = time.time()
    out_dir = train_dir / "ckpt"
    out_dir.mkdir(exist_ok=True)
    cmd = [
        str(GLYPH_TRANSFER),
        "--device", "flex",
        "--input", str(train_dir / "src.raw"),
        "--target", str(train_dir / "dst.raw"),
        "--initial", str(BASE_CKPT),
        "--out", str(out_dir),
        "--detail", "--quad",
        "--size", "256",
        "--batch", "16",
        "--epochs", "4",
        "--lr", "0.0005",
        "--coverage", "0.02",
        "--edge", "0.04",
    ]
    subprocess.run(cmd, check=True)
    print(f"Fine-tuning finished in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
