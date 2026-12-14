"""Split precomposed kana by base across scripts, and by complete typeface.

The four support glyphs are always available, along with the unvoiced base.
Compositions with no NFC precomposed scalar are kept out of measurement.
"""

import argparse
import json
from pathlib import Path
import unicodedata as ud

import cv2
import numpy as np
from PIL import Image

from cubic import samples
from letter import Letters, raster
from print_data import Face, KANA, distance
from sources import FACES, ROOT, fonts

SIGNS = "\u3099\u309a"
SUPPORT = "づぺヅペ"
VOICED = "".join(ch for ch in KANA if ud.normalize("NFD", ch)[-1] in SIGNS)
PARTITION = {"train": "きこさしせちてふへ", "val": "けすひ", "test": "かくそたとはほうわゐゑを"}


def split(c):
    if c in SUPPORT:
        return "support"
    base = ud.normalize("NFD", c)[0]
    b = chr(ord(base) - 96) if ord(base) >= 0x30A0 else base
    if b == "つ":
        raise ValueError("reserved support")
    return next(k for k, t in PARTITION.items() if b in t)


def stages(q):
    return "".join(c for c in VOICED if split(c) == q)


assert len(stages("train") + stages("val") + stages("test")) + len(SUPPORT) == len(VOICED)
assert set(stages("train")).isdisjoint(stages("test"))


def reference(base, sign):
    return SUPPORT[(2 if ord(base) >= 0x30A0 else 0) + SIGNS.index(sign)]


def box(loops):
    p = np.concatenate(samples(loops))
    return np.r_[p.min(0), p.max(0)].astype("float32")


def marks(book):
    # Isolate whole contours, including the inside of the ring, using the
    # unusually open upper right corner in ヅ and ペ. Re-use within each script.
    result = {}
    for s in SUPPORT:
        loops = book.read(s)
        marks = []
        extent = book.glyphs[book.cmap[ord(s)]].width * (128 / book.scale)
        begin = extent * (0.43 if s in "ぺペ" else 0.52)
        for path in loops:
            x, y, r, b = box([path])
            if x >= begin and b <= 87 and r - x <= 52 and b - y <= 52:
                marks.append(path)
        result[s] = marks
    for i, s in enumerate(SUPPORT):
        other = SUPPORT[i ^ 2]
        if len(result[s]) < 2 and len(result[other]) == 2:
            result[s] = result[other]
        if not result[s]:
            raise ValueError(f"{s} から点の輪郭を抽出できません")
    return result


def list_faces(split):
    return (FACES["train"] + FACES["content"]) if split == "train" else FACES[split]


def audit(root, names):
    tiles = []
    for name in names:
        with Letters(fonts(root)[name]) as book:
            try:
                parts = marks(book)
            except ValueError as e:
                print(name, e)
                continue
            ma = raster(list(parts.values()))
            if [len(v) for v in parts.values()] != [2] * 4:
                print(name, [len(v) for v in parts.values()])
            tiles.append(
                np.hstack(
                    [
                        cv2.resize(255 - m[:66, 64:], (36, 36), interpolation=cv2.INTER_AREA)
                        for m in ma
                    ]
                )
            )
    tiles += [np.zeros_like(tiles[0])] * (4 - len(tiles) % 4)
    return np.hstack([np.vstack(v) for v in np.split(np.stack(tiles), 4)])


def fetch(file, chars):
    face = Face(file)
    records = []
    data = []
    with Letters(file) as book:
        points = marks(book)
        images = raster(list(points.values()))
        boxes = np.stack([box(v) for v in points.values()])
        for q in chars:
            base, sign = ud.normalize("NFD", q)
            ref = reference(base, sign)
            index = SUPPORT.index(ref)
            glyph = face.draw(q)
            a = face.draw(base)
            if glyph is None or a is None:
                continue
            triple = (a, images[index], glyph)
            data.append(np.stack([distance(v) for v in triple]))
            records.append(dict(ch=q, base=base, source=ref, idx=index))
    return records, np.stack(data), boxes


def prepare(root):
    dst = root / "marks"
    dst.mkdir(parents=True, exist_ok=True)
    print({k: stages(k) for k in PARTITION})
    names = sum([list_faces(s) for s in ["train", "val", "test", "final"]], [])
    assert len(set(names)) == len(names)
    Image.fromarray(audit(root, names)).save(dst / "audit.png")
    for name in names:
        letters = SUPPORT + stages("train") if name in list_faces("train") else SUPPORT
        rec, imgs, boxes = fetch(fonts(root)[name], letters)
        np.savez_compressed(
            dst / (name + ".npz"),
            images=np.round(imgs.clip(-31, 31) * 32).astype("int16"),
            boxes=boxes,
            query=np.array([r["ch"] for r in rec]),
            source=np.array([r["idx"] for r in rec]),
        )
        print(name, len(rec), flush=True)
    (dst / "split.json").write_text(
        json.dumps(
            dict(families=names, support=SUPPORT, sets={k: stages(k) for k in PARTITION}),
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    prepare(**vars(p.parse_args()))
