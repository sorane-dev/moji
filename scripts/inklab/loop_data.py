"""Inventory of exact CFF loops seen in training ideographs.

Each row starts on an anchor and closes implicitly. Two off-curve points
mean a cubic, none mean a line. Normalize only the closing convention.
Coordinates are integer design units in a 1000-unit square, y down.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from cubic import Contours
from sources import ROOT, FACES, fonts, hash_of
from tree_data import Corpus
from pieces_data import STYLES


def extract(ops, p):
    assert ops[0] == "moveTo" and ops[-1] == "closePath"
    anchors = [1]
    for t in ops[1:-1]:
        if t == "curveTo":
            anchors.extend([0, 0, 1])
        else:
            assert t == "lineTo"
            anchors.append(1)
    u = np.rint(p / 0.128).astype("int16")
    assert len(anchors) == len(u) and abs(u * 0.128 - p).max() < 1.0e-3
    if np.array_equal(u[0], u[-1]):
        if len(u) == 1:
            raise ValueError("empty contour")
        anchors.pop()
        u = u[:-1]
    return u, np.array(anchors, np.uint8)


def reconstruct(coords, on):
    x = np.asarray(coords)
    ix = np.flatnonzero(on)
    assert ix[0] == 0
    steps = np.diff(np.r_[ix, len(x)])
    assert np.all((steps == 1) | (steps == 3))
    pts = x if steps[-1] == 1 else np.vstack((x, x[0]))
    commands = (
        ["moveTo"]
        + ["lineTo" if t == 1 else "curveTo" for t in steps[: len(ix) - int(steps[-1] == 1)]]
        + ["closePath"]
    )
    return tuple(commands), pts.astype("float32") * 0.128


def unpack(path):
    return [extract(*loop) for loop in path]


class Loops:
    def __init__(self, root, style, corpus=None, kind="loop-data"):
        self.style = style
        self.k = STYLES.index(style)
        c = corpus or Corpus(root)
        base = root / kind / style
        self.stamp = hash_of(base / "config.json")
        meta = json.loads((base / "config.json").read_text())
        self.meta = meta
        self.rows = c.rows["train"]
        assert meta["corpus"] == c.version
        for name, key in meta["files"].items():
            path = base / (name + ".npy")
            assert key == hash_of(path)
            setattr(self, name, np.load(path, mmap_mode="r"))
        assert len(self.glyph) == len(self.rows) + 1 and self.glyph[-1] == len(self.loop) - 1
        assert self.loop[-1] == len(self.anchor) == len(self.coords)

    def ids(self, i):
        assert 0 <= i < len(self.rows)
        return range(self.glyph[i], self.glyph[i + 1])

    def raw(self, j):
        assert 0 <= j < len(self.loop) - 1
        t = slice(self.loop[j], self.loop[j + 1])
        return self.coords[t], self.anchor[t]

    def paths(self, ids):
        return [reconstruct(*self.raw(j)) for j in ids]


def build(root, style, limit=0):
    t0 = monotonic()
    k = STYLES.index(style)
    c = Corpus(root)
    folder = root / ("loop-data" if not limit else "loop-pilot") / style
    folder.mkdir(exist_ok=True, parents=True)
    path = fonts(root)[FACES["content"][k]]
    assert hash_of(path) == c.config["fonts"][k]
    face = Contours(path)
    glyph = [0]
    loop = [0]
    pts = []
    anchor = []
    for i, (letter, q, _) in enumerate(c.rows["train"]):
        if limit and i >= limit:
            break
        for u, m in unpack(face.read(letter)):
            pts.append(u)
            anchor.append(m)
            loop.append(loop[-1] + len(u))
        assert len(pts) > glyph[-1]
        glyph.append(len(pts))
        if (i + 1) % 2048 == 0:
            print(style, i + 1, len(loop) - 1, loop[-1], round(monotonic() - t0, 2), flush=True)
            face.cache.clear()
    face.close()
    arrays = dict(
        coords=np.vstack(pts),
        anchor=np.concatenate(anchor),
        loop=np.array(loop, np.int32),
        glyph=np.array(glyph, np.int32),
    )
    info = dict(
        letters=len(glyph) - 1,
        loops=len(loop) - 1,
        points=loop[-1],
        corpus=c.version,
        font=c.config["fonts"][k],
        files={},
    )
    for name, value in arrays.items():
        path = folder / (name + ".npy")
        np.save(path, value)
        info["files"][name] = hash_of(path)
    (folder / "config.json").write_text(json.dumps(info, indent=1) + "\n")
    print(style, info, round(monotonic() - t0, 2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", choices=STYLES, nargs="+", default=STYLES)
    p.add_argument("--limit", type=int, default=0)
    a = p.parse_args()
    for s in a.style:
        build(a.root, s, a.limit)
