"""Prepare observed weights and real print targets for the stroke model.

A small table of signed distances allows approximate differentiable
printing during training. It is *never* converted back to vectors. The
final drawings are made by the stroke renderer, then by the pen.
"""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from itertools import batched
from pathlib import Path
from time import monotonic
import json

import cv2
import numpy as np
from fontTools.svgLib.path import parse_path

from elastic_curves import Convert, polygon, render as paint
from print_data import Face, distance
from sources import CHARS, ROOT, fonts, hash_of
from tip_body import kage_material
from tip_stocks import baseline, stage, render, DUMP, SOURCE

N = 64
V = 6.5
H = 4.8
ROLES = ("Straight", "QuadCurve", "VertSweep", "Bend", "CubicCurve", "OtsuCurve")
MAX = 32
UNIT = 16
TRAIN = [
    ("NotoSerifCJK-Light", 0),
    ("NotoSerifCJK-Regular", 0),
    ("NotoSerifCJK-Bold", 0),
    ("NotoSerifJP[wght]", 900),
    ("NotoSerifJP[wght]", 810),
    ("KaiseiOpti-Regular", 0),
    ("KaiseiOpti-Bold", 0),
    ("ShipporiMincho-Regular", 0),
    ("ShipporiMincho-Bold", 0),
    ("ZenOldMincho-Regular", 0),
    ("ZenOldMincho-Bold", 0),
    ("NotoSansCJK-Light", 0),
    ("NotoSansCJK-Regular", 0),
    ("NotoSansCJK-Bold", 0),
    ("NotoSansJP[wght]", 900),
    ("NotoSansJP[wght]", 810),
    ("ZenKakuGothicNew-Regular", 0),
    ("ZenKakuGothicNew-Bold", 0),
    ("MPLUS1p-Regular", 0),
    ("MPLUS1p-Bold", 0),
    ("MPLUS1[wght]", 900),
]
GOTHIC = 11


def text():
    return "".join(CHARS[k] for k in ("train", "val"))


def plate(svg):
    if not svg:
        return np.full((N, N), -127, np.int8)
    pen = Convert(None, 0.64, 0)
    parse_path(svg, pen)
    if not pen.loops:
        return np.full((N, N), -127, np.int8)
    x, tags, ends = polygon(pen.loops)[:3]
    mask = paint(x * [1, -1], tags, ends, N)
    return np.rint(distance(mask) * UNIT).clip(-127, 127).astype(np.int8)


def packet(items):
    cv2.setNumThreads(1)
    letters = []
    strokes = []
    for c, stock in items:
        letters.append(c)
        data = [[plate(v) for v in row] for row in zip(*stock, strict=True)]
        strokes.extend(data)
    return letters, np.stack(strokes)


def generate(o, path):
    labels = text()[: o.limit or None]
    bank = kage_material(o.root, set(labels))
    labels = "".join(c for c in labels if 0 < len(bank[c]) <= MAX)
    offsets = np.cumsum([0, *[len(bank[c]) for c in labels]])
    table = np.lib.format.open_memmap(
        path / "stock.npy",
        mode="w+",
        dtype=np.int8,
        shape=(int(offsets[-1]), 2, 4, N, N),
    )
    recipes = [
        stage(baseline(g, o.source), g, v, h)
        for g in (False, True)
        for v, h in [(0, 0), (V, 0), (0, H), (V, H)]
    ]
    start = monotonic()
    k = 0
    series = render(o.root, recipes, labels, o.source, o.dump, o.build)
    with ProcessPoolExecutor(max_workers=o.jobs) as pool:
        for batch in batched(batched(series, 16), 4 * o.jobs):
            for cs, data in pool.map(packet, batch):
                n = k + len(cs)
                assert "".join(cs) == labels[k:n]
                table[offsets[k] : offsets[n]] = data.reshape(-1, 2, 4, N, N)
                k = n
            print(k, len(labels), offsets[k], round(monotonic() - start, 1), flush=True)
    assert k == len(labels)
    table.flush()
    (path / "stock.json").write_text(
        json.dumps(
            dict(
                text=labels,
                offsets=offsets.tolist(),
                specs=recipes,
                n=N,
                unit=UNIT,
                dump=hash_of(o.dump),
            ),
            ensure_ascii=False,
        )
    )


def target(args):
    root, name, weight = args
    path = fonts(root)[name]
    face = Face(path, N, weight=weight or None)
    result = np.zeros((len(text()), N, N), np.uint8)
    for i, c in enumerate(text()):
        mask = face.draw(c)
        if mask is not None:
            result[i] = mask
    return result, dict(face=name, weight=weight, sha=hash_of(path))


def prints(o, path):
    with ProcessPoolExecutor(max_workers=o.jobs) as pool:
        labels = []
        arrays = []
        for figures, mark in pool.map(target, [(o.root, *t) for t in TRAIN]):
            print(mark["face"], mark["weight"], figures.any((1, 2)).sum(), flush=True)
            labels.append(mark)
            arrays.append(figures)
    np.save(path / "proofs.npy", np.stack(arrays))
    (path / "proofs.json").write_text(
        json.dumps(dict(faces=labels, text=text()), ensure_ascii=False)
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("task", choices=["stocks", "prints"])
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", type=Path, default=SOURCE)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--jobs", default=3, type=int)
    p.add_argument("--limit", default=0, type=int)
    p.add_argument("--build", action="store_true")
    args = p.parse_args()
    base = args.root / "nibs" / ("press" if not args.limit else "press-pilot")
    base.mkdir(exist_ok=True)
    (generate if args.task == "stocks" else prints)(args, base)
