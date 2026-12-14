"""Build contour correspondences from completed typefaces.

Unify overlaps, remove extremely small islands, record the number of
outside contours and counters. There are no pre-aligned interpolation
masters. Only the 40 training fonts may supply outlines.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
from time import monotonic

import numpy as np
import pathops

from cubic import draw, sample_path
from elastic_curves import Contours, Convert
from kana_data import HIRA, KATA, PANEL, files, index
from sources import ROOT, hash_of

CHARS = HIRA + KATA


def signed_area(p):
    x, y = p.T
    return float(0.5 * (x @ np.roll(y, -1) - y @ np.roll(x, -1)))


def loops_of(contours):
    raw = pathops.Path()
    draw(contours, raw.getPen(), False, False)
    for angle in (0.0, 0.131, 0.32):
        c, s = np.cos(angle), np.sin(angle)
        try:
            q = pathops.simplify(raw.transform(c, s, -s, c), clockwise=True)
            break
        except pathops.PathOpsError:
            if angle == 0.32:
                raise
    records = []
    for comp in q.contours:
        if comp.area < 45:
            continue
        r = Convert(None, 1.0, 0.0)
        comp.draw(r)
        if not r.loops:
            continue
        [(ops, points)] = r.loops
        points[:, 1] *= -1.0
        # Temporarily densify quadrature along the original outline, including
        # the implicit close. Invert the numerical rotation if it was used.
        x = np.asarray(points) @ np.array([[c, -s], [s, c]]) * 0.128
        p = sample_path(ops, 2.0 * x) / 2.0
        if abs(signed_area(p)) < 0.55:
            continue
        if comp.clockwise != (signed_area(p) < 0):
            p = p[::-1]
        records.append(p)
    return sorted(records, key=lambda p: (signed_area(p) > 0, -abs(signed_area(p))))


def collect(root):
    t = monotonic()
    out = root / "kana-atlas"
    out.mkdir(parents=True, exist_ok=True)
    points = []
    sizes = []
    glyphs = [0]
    topologies = []
    sources = {}
    for key in PANEL["train"]:
        filename = files(root)[key]
        book = Contours(filename)
        sources[key] = hash_of(filename)
        topo = []
        try:
            for ch in CHARS:
                rings = loops_of(book.get(ch))
                count = sum(signed_area(p) < 0 for p in rings)
                if not count:
                    raise ValueError((key, ch))
                topo.append((count, len(rings) - count))
                for r in rings:
                    points.append(r)
                    sizes.append(len(r))
                glyphs.append(len(points))
        finally:
            book.close()
        print(key, len(points), round(monotonic() - t, 1), flush=True)
        topologies.append(topo)
    z = np.array(topologies)
    np.savez(
        out / "rings.npz",
        p=np.vstack(points).astype(np.float32),
        offset=np.cumsum([0, *sizes]),
        glyph=np.array(glyphs),
        shape=z,
        measure=np.load(root / "kana/measured.npy")[0][:, index(CHARS)],
    )
    freq = [Counter(map(tuple, row)) for row in z.transpose(1, 0, 2)]
    counts = [sorted(g.values(), reverse=True) for g in freq]
    cfg = dict(
        chars=CHARS, fonts=PANEL["train"], counts=counts, n=hash_of(out / "rings.npz"), hash=sources
    )
    (out / "sources.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")
    print(
        "min common",
        min(g[0] for g in counts),
        "2 modes >= 4",
        sum(len(g) > 1 and g[1] >= 4 for g in counts),
        flush=True,
    )
    print(
        " ".join(
            ch + ",".join(map(str, t)) for ch, t in zip(CHARS, counts, strict=True) if len(t) > 1
        ),
        flush=True,
    )


class Data:
    def __init__(self, root):
        self.folder = root / "kana-atlas"
        self.meta = json.loads((self.folder / "sources.json").read_text())
        assert self.meta["chars"] == CHARS and self.meta["fonts"] == PANEL["train"]
        with np.load(self.folder / "rings.npz") as z:
            self.points = z["p"]
            self.offset = z["offset"]
            self.glyphs = z["glyph"]
            self.shape = z["shape"]
            self.measure = z["measure"]

    def rings(self, f, j):
        start = f * len(CHARS) + j
        a, b = self.glyphs[start : start + 2]
        idx = self.offset[a : b + 1]
        return [self.points[start_node:r].astype(float) for start_node, r in zip(idx, idx[1:])]

    def standard(self, f, j):
        v = self.measure[f, j]
        return [(a / 128.0 - v[1:3]) * np.exp(-v[3:5]) for a in self.rings(f, j)]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    collect(p.parse_args().root)
