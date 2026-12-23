"""Classify near-threshold pixels on a shifted 2048-unit raster grid.

For a 256 px observation a whole-pixel shift is an integer number of
FreeType 26.6 units at both 24 and 48 px. Use this to get *new* low-res
labels from the source font for training, without interpolating the labels.
No shift, reference, identifier or extra view is used for a prediction.
"""

import argparse
import time
from pathlib import Path

import freetype as ft
import numpy as np
from comparison import read
from fidelity import Master
from highres import IPAMJ
from metrics import save_json
from prepare import digest, render
from raster_proxy import master

CONTEXT = {24: 24, 48: 16, 128: 12}
OFFSETS = (
    (0, 0),
    (3, -2),
    (-4, 3),
    (-2, -4),
    (4, 4),
    (1, 2),
    (-3, 1),
    (2, -3),
    (-1, 4),
)


def area_float(raw, s):
    if raw.dtype != np.uint8 or raw.shape[1:] != (256, 256) or s not in CONTEXT:
        raise ValueError("expected 256 px observations and 24, 48 or 128 px output")
    # Integer numerator for the common thirds of the 256 px grid.
    span = 256 * 3 // s
    left = (np.arange(s) * span)[:, None]
    pos = (np.arange(256) * 3)[None, :]
    a = np.minimum(pos + 3, left + span) - np.maximum(pos, left)
    kernel = np.maximum(0, a).astype(np.float32)
    return kernel @ raw.astype(np.float32) @ kernel.T / (span * span)


def windows(raw, s, band):
    area = area_float(raw, s)
    idx = np.where(np.abs(area - 127.5) <= band)
    _, y, x = idx
    phase = (
        ((y % 3) * 3 + x % 3).astype(np.uint8)
        if s != 128
        else np.zeros_like(y, dtype=np.uint8)
    )
    return (extract(raw, s, idx), phase, area[idx]), idx, area


def extract(raw, s, idx):
    n, y, x = idx
    w = CONTEXT[s]
    yy, xx = np.rint((np.array([y, x]) + 0.5) * (256 / s)).astype(int)
    pad = np.pad(raw, ((0, 0), (w // 2, w // 2), (w // 2, w // 2)))
    view = np.lib.stride_tricks.sliding_window_view(pad, (w, w), axis=(1, 2))
    return view[n, yy, xx]


def shift(raw, dx, dy):
    if dx == dy == 0:
        return raw
    h, w = raw.shape[-2:]
    if abs(dx) >= w or abs(dy) >= h:
        raise ValueError("invalid offset")
    y0, y1 = max(dy, 0), min(h, h + dy)
    x0, x1 = max(dx, 0), min(w, w + dx)
    moved = np.zeros_like(raw)
    moved[:, y0:y1, x0:x1] = raw[:, y0 - dy : y1 - dy, x0 - dx : x1 - dx]
    return moved


def shifted_teacher(source, s, dx, dy):
    if s * 64 % 256:
        raise ValueError("non-integral grid displacement")
    unit = s * 64 // 256
    y = round((round(0.88 * s) - 0.88 * s) * 64)
    source.face.set_transform(
        ft.Matrix(65536, 0, 0, 65536), ft.Vector(dx * unit, y - dy * unit)
    )
    return np.stack([render(source.face, gid, s, []) for gid in source.gids])


def examples(teacher, s, passes):
    high = teacher.images(256)
    for j, (dx, dy) in enumerate(OFFSETS[:passes]):
        raw = shift(high, dx, dy)
        if j and not np.array_equal(raw[:1], shifted_teacher_first(teacher, dx, dy)):
            raise ValueError("unexpected integer pixel alignment")
        features, idx, _ = windows(raw, s, 14 if j == 0 else 5)
        truth = shifted_teacher(teacher, s, dx, dy)
        yield (*features, truth[idx])


def shifted_teacher_first(source, dx, dy):
    source.face.set_transform(
        ft.Matrix(65536, 0, 0, 65536),
        ft.Vector(dx * 64, -dy * 64 + round((round(0.88 * 256) - 0.88 * 256) * 64)),
    )
    return render(source.face, source.gids[0], 256, [])[None]


def make_data(root, s, count, passes):
    rows = master(root, "train")
    if count < 1 or count > len(rows) or not 1 <= passes <= len(OFFSETS):
        raise ValueError("invalid sample count")
    if count > read(root / f"phase{24 if s == 128 else s}.json")["count"]:
        raise ValueError("would overlap the classifier calibration set")
    folder = root / "voting" / f"train{s}"
    folder.mkdir(parents=True, exist_ok=False)
    t = time.monotonic()
    n = 0
    with (folder / "images").open("xb") as x, (folder / "labels").open("xb") as y:
        for i in range(0, count, 128):
            teacher = Master(IPAMJ, rows[i : min(i + 128, count)])
            for grid, phase, base, label in examples(teacher, s, passes):
                grid.tofile(x)
                np.stack((phase, base, label), axis=1).astype(np.float32).tofile(y)
                n += len(label)
            if not (i + 128) % 2048:
                print(
                    "glyphs",
                    i + 128,
                    "examples",
                    n,
                    "elapsed",
                    round(time.monotonic() - t, 2),
                    flush=True,
                )
    report = {
        "n": n,
        "size": s,
        "width": CONTEXT[s],
        "glyphs": count,
        "shifts": OFFSETS[:passes],
        "training": digest(root / "train/manifest.json"),
        "font": digest(IPAMJ),
        "hashes": {p.name: digest(p) for p in folder.iterdir()},
        "seconds": time.monotonic() - t,
    }
    save_json(folder / "manifest.json", report)
    print(report, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("size", type=int, choices=CONTEXT)
    p.add_argument("--count", type=int, default=24576)
    p.add_argument("--passes", type=int)
    a = p.parse_args()
    make_data(a.root, a.size, a.count, a.passes or {24: 5, 48: 3, 128: 1}[a.size])
