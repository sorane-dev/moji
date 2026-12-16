"""Independent teachers for the lower ends of stems beside counters.

Measure the OUTSIDE lower boundary at fixed fractions of a vertical stem.
Use the bottom edge of the adjacent crossbar as the origin. A broken or
irregular aperture, detached stem or foot merged into another stroke yields
no target. There is no prediction or KAGE shape in the extraction.
"""

import argparse
import json
import os
from pathlib import Path

import cv2
import numpy as np
from print_data import Face
from sources import CHARS, fonts, hash_of

from ..weight.teacher import FACE

HOME = Path(os.environ.get("FRHOME", "work/inklab/frames"))
GRID = 6
# Keep a margin at both edges for variable weight, rasterizer uncertainty
# and for the location of the transition from the stem to the crossbar.
FRACTIONS = np.linspace(0.05, 0.95, 13)
TEACHERS = {"noto400": 400, "biz": None, "noto300": 300, "noto500": 500}


def heights(a, coords, limit):
    # First white sample at or below the observed bottom of a counter.
    # A run through to the limit is invalid, not a short black run.
    ext = a[:limit, coords]
    white = ext == 0
    return np.where(white.any(axis=0), white.argmax(axis=0), 1e4)


def measure(img, x0, x1, y0, y1, sgn, g):
    # x0..x1 are the inner white span and y1 the last white row.
    ys = [y1 - round(t * g) for t in (1.5, 3.1, 4.5)]
    if ys[-1] <= y0:
        return
    mid = (x0 + x1) // 2

    def extent(y):
        a = img[y, : mid + 1][::-1] if sgn < 0 else img[y, mid:]
        if a[0]:
            return
        i = int(a.argmax())
        j = i + int((a[i:] == 0).argmax())
        if not 2 * g <= j - i <= 23 * g:
            return
        if sgn == -1:
            return mid + 1 - j, mid + 1 - i
        return mid + i, mid + j

    limits = [extent(y) for y in ys]
    if any(v is None for v in limits):
        return
    if np.ptp(limits, axis=0).max() > 1.1 * g:
        return
    left, right = limits[0]
    if abs(right - x0 if sgn < 0 else left - x1 - 1) > 2 * g:
        return
    w = right - left
    a = img[y1 + 1 :]
    if a.shape[0] < 2:
        return
    gap_bound = min(10 * g, int((x1 - x0) * 0.60))
    inward = np.arange(max(2, int(0.8 * g)), gap_bound, max(1, g // 3))
    if len(inward) < 4:
        return
    slots = right + inward if sgn < 0 else left - 1 - inward
    if min(slots) < 0 or max(slots) >= img.shape[1]:
        return
    h = heights(a, slots, 18 * g)
    thick = np.median(h)
    if not 0.7 * g <= thick <= 14 * g or (abs(h - thick) > 1).mean() > 0.24:
        return
    ix = np.minimum(right - 1, (left + w * FRACTIONS).astype(int))
    pos = heights(a, ix, 45 * g)
    stem = (pos - thick) / g
    if (
        stem.max() < 0.18
        or stem.min() < -0.26
        or stem.max() > 29
        or np.ptp(stem) > 12
        or np.max(np.abs(np.diff(stem))) > 3.5
    ):
        return
    close = np.arange(left + 2, right - 2, max(1, g // 2))
    rest = a[int(pos.max()) + 1 : 40 * g, close]
    if len(rest) > 0 and rest.any():
        space = rest.any(axis=1).argmax() / g
    else:
        space = 40.0
    return [
        sgn,
        (left + right) / 2 / g,
        (y1 + 1 + thick / 2) / g,
        w / g,
        thick / g,
        float(space),
        *stem.tolist(),
    ]


def labels(ink, g=GRID):
    if ink is None:
        return []
    img = np.uint8(ink >= 128)
    curves, tree = cv2.findContours(img, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    found = []
    if tree is None:
        return found
    for v, link in zip(curves, tree[0], strict=True):
        if link[3] < 0:
            continue
        x, y, w, h = cv2.boundingRect(v)
        if min(w, h) < 5.2 * g or cv2.contourArea(v) < w * h * 0.78:
            continue
        for direction in (-1, 1):
            data = measure(img, x + 1, x + w - 2, y + 1, y + h - 2, direction, g)
            if data:
                found.append(data)
    return found


def collect(name):
    path = fonts()["BIZUDMincho-Regular"] if name == "biz" else FACE
    w = TEACHERS[name]
    face = Face(path, 200 * GRID, weight=w)
    rows = {}
    n = 0
    for part, letters in CHARS.items():
        for c in letters:
            rows[c] = labels(face.draw(c))
            n += len(rows[c])
        print(part, len(rows), n, flush=True)
    report = {
        "target": name,
        "hash": hash_of(path),
        "grid": GRID,
        "x": FRACTIONS.tolist(),
        "profiles": rows,
    }
    out = HOME / "teachers"
    out.mkdir(exist_ok=True, parents=True)
    path = out / (name + ".json")
    path.write_text(
        json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    print(name, "samples", n, "zero", sum(not v for v in rows.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("face", choices=TEACHERS.keys(), nargs="+")
    args = parser.parse_args()
    for name in args.face:
        collect(name)
