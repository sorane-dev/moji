"""Learn older spellings, marks, punctuation and vertical forms on the same panel.

Synthetic labels in the private area identify training channels only, and
never enter the font's cmap. Every slot has a registered set of contours,
a name and an observation in the same 128-unit em as the kana.
"""

from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np

from atlas_data import loops_of, signed_area
from atlas_match import align, reduce
from bearings_data import layout, shapes
from elastic_curves import Contours, render, polygon
from kana_data import PANEL, files, properties
from kana_fit import Press, cubic
from kana_master import compile_basis, FOLDER
from kana_rules import weights, zscore
from marks_data import SUPPORT
from panel_context import write
from sources import ROOT, hash_of

EXTRA = "ゐゑヰヱゝゞヽヾ々〇ー・、。…‥！？「」『』（）〈〉《》【】［］｛｝〔〕，．：；"
ROTATED = "ー、。…‥「」『』（）〈〉《》【】［］｛｝〔〕，．：；"
VERT = {c: chr(0xE040 + i) for i, c in enumerate(ROTATED)}
MARK = {c: chr(0xE010 + i) for i, c in enumerate(SUPPORT)}
SLOTS = EXTRA + "".join(VERT.values()) + "".join(MARK.values())
DEST = "kana-parts"


def isolate(book, s):
    # Pick a floating accent above one of the four low and open bodies.
    out = []
    for path in book.get(s):
        p = path[1]
        if (
            p[:, 0].min() >= 128 * (0.43 if s in "ぺペ" else 0.52)
            and p[:, 1].max() <= 87
            and np.ptp(p, 0).max() < 55
        ):
            out.append(path)
    if not out:
        raise ValueError(s + " has no visible sign")
    return out


def variant(book, font, c):
    h = int(layout(font, c, False)[0][0])
    v = int(layout(font, c, True)[0][0])

    def rotate():
        # Some cuts leave shaping to the layout engine. If necessary
        # normalize their upright impression for the common vertical slot.
        path = book.get(c)
        if c in "，．":
            return [(ops, p + np.array([64.0, -64.0])) for ops, p in path]
        return [(ops, np.column_stack([128 - p[:, 1], p[:, 0]])) for ops, p in path]

    if h == v:
        return rotate()
    # Read the glyph returned by HarfBuzz without mutating the source cmap.
    old = book.map
    book.map = {0xE07F: book.font.getGlyphName(v)}
    try:
        found = book.get(chr(0xE07F))
    except ValueError as error:
        if str(error) != "empty contour":
            raise
        found = None
    finally:
        book.map = old
    # Some vertical colon GIDs merely shift an upright drawing. Normalize
    # the direction before aligning examples of the Tr punctuation class.
    if found and c in "：；":
        spans = np.ptp(np.vstack([p for _, p in found]), axis=0)
        if spans[1] > spans[0]:
            return rotate()
    return found or rotate()


class Panel:
    def __init__(self, root):
        sources = files(root)
        self.fingerprints = {}
        self.rows = []
        self.width = []
        self.loops = []
        self.topology = []
        press = Press(root / FOLDER)
        for name in PANEL["train"]:
            path = sources[name]
            self.fingerprints[name] = hash_of(path)
            reader = Contours(path)
            try:
                hb = shapes(path)
                glyphs = [reader.get(c) for c in EXTRA]
                glyphs.extend(variant(reader, hb, c) for c in VERT)
                glyphs.extend(isolate(reader, c) for c in MARK)
            finally:
                reader.close()
            masks = np.stack([render(*polygon(g)[:3]) for g in glyphs])
            if (masks.sum(axis=(1, 2)) < 510).any():
                raise ValueError((name, [SLOTS[i] for i, k in enumerate(masks) if k.sum() < 510]))
            self.rows.append(properties(masks))
            self.width.append(np.stack([press.apply(*cubic(g)) for g in glyphs]))
            rings = [loops_of(g) for g in glyphs]
            shape = []
            for c, items in zip(SLOTS, rings, strict=True):
                b = sum(signed_area(r) < 0 for r in items)
                if not b:
                    raise ValueError((name, c))
                shape.append((b, len(items) - b))
            self.topology.append(shape)
            self.loops.append(rings)
        self.measure = np.array(self.rows)
        self.shape = np.array(self.topology)
        self.mean, self.scale = zscore(self.measure, weights(PANEL["train"]))

    def standard(self, f, j):
        v = self.measure[f, j]
        return [(p / 128.0 - v[1:3]) * np.exp(-v[3:5]) for p in self.loops[f][j]]


def build(root):
    start = monotonic()
    data = Panel(root)
    book = {}
    width = np.array(data.width)
    arrays = dict(
        measure=data.measure,
        mean=data.mean,
        scale=data.scale,
        ratio=width[:, :, 6] - width[:, :, 7],
    )
    for j, c in enumerate(SLOTS):
        rows = book[c] = []
        for topology, n in Counter(map(tuple, data.shape[:, j])).most_common():
            if n < 4:
                continue
            ids = np.flatnonzero((data.shape[:, j] == topology).all(1))
            rings, _, _ = align(data, j, ids)
            mean, basis, codes, retained = reduce(np.concatenate(rings, axis=1))
            source = dict(
                center=mean, basis=basis, code=codes.astype("<f4"), n=[v.shape[1] for v in rings]
            )
            tag = f"{ord(c):x}-{len(rows)}"
            item = dict(
                id=tag, classes=ids.tolist(), topology=list(map(int, topology)), dim=len(basis)
            )
            meta, y, z = compile_basis(source, data.mean[j], item, 1.12)
            meta["retained"] = retained
            arrays[tag] = y
            arrays[tag + "-codes"] = z
            rows.append(meta)
        print(
            c,
            hex(ord(c)),
            [(q["signature"], len(q["sources"]), sum(q["lengths"])) for q in rows],
            round(monotonic() - start, 2),
            flush=True,
        )
        if not rows:
            raise ValueError(c)
    folder = root / DEST
    folder.mkdir(exist_ok=True)
    path = folder / "extra.npz"
    np.savez_compressed(path, **arrays)
    write(
        folder / "extra.json",
        dict(
            forms=book,
            letters=SLOTS,
            faces=PANEL["train"],
            inputs=data.fingerprints,
            vertical=VERT,
            marks=MARK,
            sha=hash_of(path),
        ),
    )
    print(path, path.stat().st_size, len(book), sum(map(len, book.values())), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    build(p.parse_args().root)
