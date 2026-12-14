"""Unhinted alpha and narrow signed distances in a fixed em. No glyphwise fit."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from ctypes import string_at
import json
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

from sources import ROOT, FACES, CHARS, fonts

cv2.setNumThreads(1)
REF = CHARS["probes"]
KANA = "".join(chr(i) for lo, hi in [(0x3041, 0x3097), (0x30A1, 0x30FB)] for i in range(lo, hi))
KREF = "あきすねのひへむアイエシツマリー".replace("ー", "ヤ")
KTEST = "かくこさたぬなほまもりれわをんびふめろゆカクコサタヌナホモヒレワヲンビフメロユセ"
KVAL = "けちてにるそばよケチテニルソバヨ"
KTRAIN = "".join(q for q in KANA if q not in (KREF + KTEST + KVAL))
assert set(KANA) == set(KREF + KTEST + KVAL + KTRAIN) and len(KANA) == len(set(KANA)) == len(
    KREF + KTEST + KVAL + KTRAIN
)
ORDER = (
    REF
    + KREF
    + CHARS["train"]
    + KTRAIN
    + CHARS["val"]
    + KVAL
    + CHARS["test"]
    + KTEST
    + CHARS["show"]
)
assert len(ORDER) == len(set(ORDER))
SIZE = 128


def ascent(font):
    if "OS/2" in font:
        o = font["OS/2"]
        a = o.sTypoAscender / font["head"].unitsPerEm
        d = o.sTypoDescender / font["head"].unitsPerEm
        if abs(a - d - 1) < 0.05 and 0.7 < a <= 1:
            return a
    return 0.88


class Face:
    def __init__(self, path, n=SIZE, index=0, weight=None):
        font = TTFont(path, fontNumber=index, lazy=True)
        self.ascent = ascent(font)
        font.close()
        self.face = ft.Face(str(path), index=index)
        if weight is not None:
            axes = self.face.get_variation_info().axes
            self.face.set_var_design_coords(
                [weight if ax.tag == "wght" else ax.default for ax in axes]
            )
        self.n = n
        self.face.set_pixel_sizes(0, n)
        baseline = round(self.ascent * n)
        self.face.set_transform(
            ft.Matrix(65536, 0, 0, 65536), ft.Vector(0, round((baseline - self.ascent * n) * 64))
        )
        self.baseline = baseline

    def draw(self, ch):
        return self.draw_gid(self.face.get_char_index(ord(ch)))

    def draw_gid(self, gid):
        n = self.n
        f = self.face
        if not gid:
            return None
        f.load_glyph(
            gid,
            ft.FT_LOAD_RENDER
            | ft.FT_LOAD_NO_HINTING
            | ft.FT_LOAD_NO_AUTOHINT
            | ft.FT_LOAD_NO_BITMAP,
        )
        g = f.glyph
        x = g.bitmap_left
        y = self.baseline - g.bitmap_top
        bm = g.bitmap
        h, w, p = bm.rows, bm.width, bm.pitch
        if not (w and h) or x >= n or y >= n or x + w <= 0 or y + h <= 0:
            return None
        data = np.frombuffer(string_at(bm._FT_Bitmap.buffer, h * p), dtype=np.uint8).reshape(h, p)[
            :, :w
        ]
        arr = np.zeros((n, n), np.uint8)
        a, b = max(x, 0), max(y, 0)
        c, d = min(x + w, n), min(y + h, n)
        arr[b:d, a:c] = data[b - y : d - y, a - x : c - x]
        return arr if arr.any() else None


def distance(a):
    """Signed center-to-boundary distance; the one-pixel transition follows coverage."""
    mask = (a >= 128).astype(np.uint8)
    inner = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
    outer = cv2.distanceTransform(1 - mask, cv2.DIST_L2, 5)
    q = inner - outer
    q -= np.sign(q) * 0.5
    band = (a > 0) & (a < 255)
    q[band] = a[band].astype(np.float32) * (1 / 255) - 0.5
    return q


def field(a):
    d = np.rint(distance(a) * 20).clip(-127, 127) + 128
    return np.stack([a, d.astype(np.uint8)], -1)


def fields(face, sequence, require=True):
    out = []
    for ch in sequence:
        img = face.draw(ch)
        if img is None:
            if require:
                raise ValueError(f"見本に {ch}（U+{ord(ch):04X}）がありません")
            a = np.zeros((face.n, face.n, 2), np.uint8)
        else:
            a = field(img)
        out.append(a)
    return np.stack(out)


def process(args):
    target, name, file, force = args
    path = target / (name + ".npy")
    mask = target / (name + ".mask.npy")
    if not force and path.exists() and mask.exists():
        return
    face = Face(file)
    z = np.lib.format.open_memmap(
        path.with_suffix(".tmp"), mode="w+", dtype="uint8", shape=(len(ORDER), SIZE, SIZE, 2)
    )
    present = np.zeros(len(ORDER), bool)
    for i, ch in enumerate(ORDER):
        a = face.draw(ch)
        if a is None:
            continue
        present[i] = True
        z[i] = field(a)
    z.flush()
    del z
    path.with_suffix(".tmp").replace(path)
    np.save(mask, present)
    if not present[: len(REF + KREF)].all():
        raise ValueError(f"missing reference in {name}")
    print(name, present.sum(), flush=True)


def prepare(root=ROOT, workers=6, force=False):
    target = root / "fields"
    target.mkdir(exist_ok=True, parents=True)
    files = fonts(root)
    groups = ["content", "train", "val", "test", "final"]
    tasks = [(target, name, files[name], force) for group in groups for name in FACES[group]]
    index = {
        "size": SIZE,
        "chars": ORDER,
        "reference": REF,
        "kana_reference": KREF,
        "kana_train": KTRAIN,
        "kana_test": KTEST,
        "kana_val": KVAL,
    }
    check = target / "index.json"
    if check.exists() and json.loads(check.read_text()) != index and not force:
        raise ValueError("character split changed, rebuild with --force")
    with ProcessPoolExecutor(max_workers=workers) as ex:
        list(ex.map(process, tasks))
    check.write_text(json.dumps(index, ensure_ascii=False, indent=1))


def indices(chars):
    return np.array([ORDER.index(c) for c in chars])


def matrix(root, face):
    return np.load(root / "fields" / (face + ".npy"), mmap_mode="r")


def coverage(root, names):
    return np.stack([np.load(root / "fields" / (name + ".mask.npy")) for name in names])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--force", action="store_true")
    prepare(**vars(p.parse_args()))
