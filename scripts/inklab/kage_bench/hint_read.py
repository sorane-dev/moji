"""Read real TT instructions at integer pen origins, 9–18 ppem, in FreeType.

The outline-matched control goes through the same interpreter. Disable the
autohinter, bitmap strikes and error recovery. Compare the resulting pixels
with components of the same font at 256 ppem. Not a human readability test.
"""

from __future__ import annotations
import argparse
from collections import Counter
from ctypes import string_at, byref, c_uint
import json

import cv2
import freetype as ft
import numpy as np

from sources import hash_of
from tip_labels import CHARS
from .probe import LAB, PIN
from .hint_build import HOME, METHODS
from .readback import pair, SCRIPTS
from .part_report import load_tsv

SIZES = list(range(9, 19))
PAD = 3


def padding(n):
    return max(PAD, (n + 7) // 8)


# In coverage out of 255. Equal influence to antialias thresholds.
LEVELS = [64, 102, 140]
FLAGS = ft.FT_LOAD_NO_AUTOHINT | ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_PEDANTIC
DENSE = "鬱鬢驚齋書警機隣鑑譲議露薔薇響観風贈"
SIMPLE = "一三川日目田回正木水心点小光渓火永紙森林朝明"
GLYPHS = CHARS["test"]
assert len(GLYPHS) == 633 and len(set(GLYPHS)) == 633


def interpreter():
    n = c_uint()
    fn = ft.raw._lib.FT_Property_Get
    code = fn(ft.get_handle(), b"truetype", b"interpreter-version", byref(n))
    if code:
        raise RuntimeError(f"FreeType property {code}")
    return {"version": ft.version(), "truetype": n.value, "flags": FLAGS}


def paths(label, volume="MJ"):
    stock = pair(label, volume, "ttf")
    return [stock, *[HOME / label / q / stock.name for q in METHODS[1:]]]


class Native:
    def __init__(self, path, size):
        self.size = size
        self.font = ft.Face(str(path))
        f = self.font
        f.set_pixel_sizes(0, size)
        self.asc = f.ascender / f.units_per_EM
        self.baseline = round(self.asc * size) + padding(size)

    def draw(self, gid, nohint=False, *, flags=FLAGS):
        assert gid > 0
        f = self.font
        f.load_glyph(gid, flags | (ft.FT_LOAD_NO_HINTING if nohint else 0))
        x = f.glyph
        advance = x.advance.x
        x.render(ft.FT_RENDER_MODE_NORMAL)
        b = x.bitmap
        assert b.pixel_mode == ft.FT_PIXEL_MODE_GRAY and b.pitch > 0 and b.width
        w, h = b.width, b.rows
        first = self.baseline - x.bitmap_top
        left = padding(self.size) + x.bitmap_left
        z = self.size + 2 * padding(self.size)
        if first < 0 or left < 0 or first + h > z or left + w > z:
            raise ValueError(("outside padded window", gid, first, left, w, h, z))
        image = np.zeros((z, z), np.uint8)
        p = np.frombuffer(string_at(b._FT_Bitmap.buffer, h * b.pitch), np.uint8).reshape(h, b.pitch)
        image[first : first + h, left : left + w] = p[:, :w]
        return image, advance


def regions(mask, ink, em):
    n, ids, stats, _ = cv2.connectedComponentsWithStats(
        np.ascontiguousarray(mask, np.uint8), connectivity=8 if ink else 4
    )
    size = stats[:, cv2.CC_STAT_AREA]
    valid = size >= 4
    valid[0] = False
    if not ink:
        frame = np.r_[ids[0, :], ids[-1, :], ids[:, 0], ids[:, -1]]
        valid[frame] = False
    dot = (stats[:, 2] <= 0.28 * em) & (stats[:, 3] <= 0.28 * em) & (size <= 0.025 * em**2)
    return ids, size, valid, dot


class Reference:
    def __init__(self, raw, baseline, em):
        self.em = em
        self.mass = raw.sum() / (em**2 * 255)
        self.base = baseline
        self.ink = regions(raw >= 128, True, em)
        self.white = regions(raw < 128, False, em)

    def project(self, size, baseline):
        # Map a high-resolution cell center to a native pixel using baseline
        # positions. Discard tiny regions under 0.5 px² after projection.
        coord = np.arange(self.em + 2 * padding(self.em)) + 0.5
        x = np.floor((coord - padding(self.em)) * size / self.em + PAD).astype(int)
        y = np.floor((coord - self.base) * size / self.em + baseline).astype(int)
        pitch = size + 2 * PAD
        assert x.min() >= 0 and y.min() >= 0 and x.max() < pitch and y.max() < pitch
        indices = (y[:, None] * pitch + x).ravel()
        maps = []
        for ids, areas, valid, dots in (self.ink, self.white):
            scale = (size / self.em) ** 2
            active = np.flatnonzero(valid & (areas * scale >= 0.5))
            bins = np.bincount(
                indices + ids.ravel() * pitch**2, minlength=pitch**2 * len(areas)
            ).reshape(-1, pitch**2)
            # A reference region is represented at a pixel if it contributes
            # at least a tenth of the pixel. A one-pixel region can straddle
            # several cells, so this deliberately includes partial coverages.
            maps.append((bins[active] * scale >= 0.1, dots[active]))
        return maps


def low_components(mask, ink):
    count, labels = cv2.connectedComponents(
        np.ascontiguousarray(mask, np.uint8), connectivity=8 if ink else 4
    )
    if not ink:
        border = np.r_[labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]]
        remap = np.arange(count)
        remap[border] = 0
        labels = remap[labels]
    return labels.ravel()


def overlap(projected, low):
    reference, small = projected
    good, idx = np.nonzero(reference)
    codes = low[idx]
    n = low.max() + 1
    m = len(reference)
    hits = np.bincount(good * n + codes, minlength=m * n).reshape(m, n)[:, 1:] > 0
    occupied = hits.any(axis=1)
    # A standalone dot must survive independently. A path counts as
    # fragmented if it touches more than one distinct low-res component.
    separate = (hits & (hits.sum(axis=0) == 1)).any(axis=1)
    return [
        m,
        int(occupied.sum()),
        int(separate.sum()),
        int((hits.sum(axis=1) > 1).sum()),
        int(small.sum()),
        int((small & separate).sum()),
    ]


COLUMNS = [
    "ink",
    "absoluteInkError",
    "verticalContrast",
    "inkComponents",
    "seenInk",
    "separateInk",
    "broken",
    "smallComponents",
    "separateSmall",
    "enclosed",
    "seenWhite",
    "separateWhite",
]


def measure(px, truth, maps, size):
    a = px.astype(float) / 255.0
    ink = a.sum() / size**2
    contrast = np.abs(np.diff(a, axis=0)).sum() / size**2
    rows = []
    for threshold in LEVELS:
        black = overlap(maps[0], low_components(px >= threshold, True))
        white = overlap(maps[1], low_components(px < threshold, False))
        rows.append(black + white[:3])
    return [ink, abs(ink - truth.mass), contrast, *np.mean(rows, 0)]


def aggregate(measures):
    n = measures.shape[0]
    stats = {}
    for k, name in enumerate(COLUMNS):
        values = measures[:, :, k]
        stats[name] = dict(
            mean=values.mean(0).round(7).tolist(),
            up=(values > values[:, 0:1] + 1.0e-7).sum(0).tolist(),
            down=(values < values[:, 0:1] - 1.0e-7).sum(0).tolist(),
        )
    for key, top, bottom in [
        ("lostWhite", "separateWhite", "enclosed"),
        ("lostSmall", "separateSmall", "smallComponents"),
        ("brokenFraction", "broken", "inkComponents"),
    ]:
        r = measures[:, :, COLUMNS.index(top)].sum(0) / measures[:, :, COLUMNS.index(bottom)].sum(
            0
        ).clip(1, None)
        stats[key] = (r if top == "broken" else 1 - r).round(7).tolist()
    return dict(n=n, items=stats)


def read_label(label):
    cv2.setNumThreads(1)
    files = paths(label)
    truth = Native(files[0], 256)
    fonts = {side: [Native(path, side) for path in files] for side in SIZES}
    out = []
    exceptions = 0
    counts = Counter()
    for i, c in enumerate(GLYPHS):
        gid = truth.font.get_char_index(ord(c))
        assert gid > 0
        raw, _ = truth.draw(gid, nohint=True)
        base = Reference(raw, truth.baseline, truth.size)
        for side, batch in fonts.items():
            maps = base.project(side, batch[0].baseline)
            raster = [f.draw(gid) for f in batch]
            assert len({a for _, a in raster}) == 1
            masks = [q for q, _ in raster]
            out.append([measure(px, base, maps, side) for px in masks])
            for name, px in zip(METHODS, masks, strict=True):
                counts[name] += int(not np.array_equal(px, masks[0]))
            if i % 37 == 0:
                ctrl = batch[0].draw(gid, nohint=True)
                for f in batch[1:]:
                    plain = f.draw(gid, nohint=True)
                    exceptions += int(not np.array_equal(plain[0], ctrl[0]) or plain[1] != ctrl[1])
        if i % 100 == 0:
            print(label, i, flush=True)
    assert not exceptions
    measures = np.asarray(out, dtype=np.float64)
    report = dict(
        pin=PIN,
        interpreter=interpreter(),
        methods=METHODS,
        thresholds=LEVELS,
        glyphs=GLYPHS,
        sizes=SIZES,
        changed=counts,
        checksums=[hash_of(p) for p in files],
        total=aggregate(measures),
        sizesTested={k: aggregate(measures[j :: len(SIZES)]) for j, k in enumerate(SIZES)},
    )
    np.savez_compressed(HOME / label / "scores.npz", values=measures)
    (HOME / label / "screen.json").write_text(
        json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    print(label, counts)


def pairs(label):
    folder = HOME / label
    table = load_tsv(LAB / "gj" / ("ttf-" + SCRIPTS[label] + ".tsv"))
    ids, lookup = np.unique(
        [[int(z[k]) for k in ("left", "right")] for z in table], return_inverse=True
    )
    lookup = lookup.reshape(-1, 2)
    ref = np.array([float(row["ref"]) for row in table])
    ix = ref < 0.92
    report = dict(
        interpreter=interpreter(),
        all=len(table),
        measurable=int(ix.sum()),
        unique=len(ids),
        labels=METHODS,
        sizes=SIZES,
    )
    full = []
    for size in SIZES:
        block = []
        for path in paths(label):
            renderer = Native(path, size)
            images = np.stack([renderer.draw(int(gid))[0].ravel() for gid in ids]).astype(np.int16)
            diff = np.abs(images[lookup[:, 0]] - images[lookup[:, 1]])
            block.append(np.stack([diff.sum(1), diff.max(1)], axis=1))
        full.append(np.stack(block, axis=1))
        print(label, size, flush=True)
    data = np.stack(full, axis=0)
    np.savez_compressed(folder / "pairs.npz", data=data, eligible=ix)
    active = data[:, ix].reshape(-1, len(METHODS), 2)
    report.update(
        n=len(active), meanPixelDifference=(active[:, :, 0].mean(0) / 255).round(6).tolist()
    )
    for key, m in [
        ("identical", active[:, :, 0] == 0),
        ("underHalfPixel", active[:, :, 0] < 128),
        ("peakBelow32", active[:, :, 1] < 32),
    ]:
        report[key] = dict(
            count=m.sum(0).tolist(),
            lost=((~m[:, 0:1]) & m).sum(0).tolist(),
            recovered=(m[:, 0:1] & ~m).sum(0).tolist(),
        )
    (folder / "ivs.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("labels", nargs="+", choices=["regular", "gothic"])
    p.add_argument("--pairs", action="store_true")
    o = p.parse_args()
    print(interpreter(), flush=True)
    for label in o.labels:
        (pairs if o.pairs else read_label)(label)
