"""Learn a raster integral from local contributions of partial source cells.

The phase augmentation uses integer shifts of the supplied native grid. A
shift of one such pixel is an integral number of 26.6 units on each target
grid. Shift the target renderer by that exact amount without resampling it.
Training and calibration always remain in their original radical partitions.
"""

import argparse
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from comparison import read
from critical import sensitive, windows
from fidelity import Master
from grid_features import segment
from highres import IPAMJ
from metrics import save_json
from prepare import digest, render, split
from raster_proxy import master
from scale_data import reduce_area, teach

SOURCE = 256
WIDTH = {24: 18, 48: 14, 128: 10}
FINE = {24: 28, 48: 18, 128: 10, 256: 8}
SEED = 314593
BLOCK = 64
SHIFTS = ((0, 0), (2, -3), (-3, 1))
BAND = (10, 6, 6)
CAP = (28, 15, 15)
COLUMNS = 45
INPUTS = ("train", "cal_train", "cal_validation")


def source(root, part):
    if part not in INPUTS:
        raise ValueError("invalid teacher split")
    base = root if part == "train" else root / "qa"
    data = master(base, part)
    if not data or any(split(r["radical"]) != part.removeprefix("cal_") for r in data):
        raise ValueError("unexpected partition")
    return data, digest(base / part / "manifest.json")


def level(side, s):
    if side not in (256, 512):
        raise ValueError("unexpected input grid")
    widths = WIDTH if side == 256 else FINE
    if s not in widths:
        raise ValueError("unsupported sampling grid")
    return widths[s]


def location(root, side, s):
    level(side, s)
    return root / ("cells" if side == 256 else "cells512") / str(s)


def config(root, part, s, side=SOURCE):
    if s not in FINE:
        raise ValueError("unsupported integral size")
    return {
        "size": s,
        "context": level(side, s),
        **({"side": side} if side != SOURCE else {}),
        "seed": SEED,
        "block": BLOCK,
        "font": digest(IPAMJ),
        "source": source(root, part)[1],
        "part": part,
        "columns": COLUMNS,
        "shifts": [list(x) for x in SHIFTS] if part == "train" else [[0, 0]],
        "bands": list(BAND),
        "limits": list(CAP),
        "ft": list(ft.version()),
    }


def translate(raw, shift):
    dy, dx = shift
    if abs(dx) >= raw.shape[-1] or abs(dy) >= raw.shape[-2]:
        raise ValueError("translation outside tile")
    image = np.roll(raw, (dy, dx), axis=(1, 2))
    if dy:
        image[:, : max(0, dy)] = 0
        if dy < 0:
            image[:, dy:] = 0
    if dx:
        image[:, :, : max(0, dx)] = 0
        if dx < 0:
            image[:, :, dx:] = 0
    return image


def labels(teacher, s, shift, side=SOURCE):
    dy, dx = shift
    if s * 64 % side:
        raise ValueError("nonintegral translation")
    unit = s * 64 // side
    base = round((round(0.88 * s) - 0.88 * s) * 64)
    teacher.face.set_transform(
        ft.Matrix(65536, 0, 0, 65536), ft.Vector(unit * dx, base - unit * dy)
    )
    return np.stack([render(teacher.face, gid, s, []) for gid in teacher.gids])


def select(raw, s, band=20, limit=None, rng=None):
    level(raw.shape[-1], s)
    if raw.shape[-1] == SOURCE:
        area = reduce_area(raw, s)
    else:
        from large_input import exact

        area = exact(raw, s)
    idx = np.nonzero(np.abs(area - 127.5) <= band)
    if limit is not None:
        weight = (
            1.0
            + sensitive(windows(area, idx)) * 1.4
            + (np.abs(area[idx] - 127.5) < 2.5)
        )
        order = np.lexsort((rng.exponential(size=len(weight)) / weight, idx[0]))
        n = idx[0][order]
        first = np.cumsum(np.r_[0, np.bincount(n, minlength=len(raw))][:-1])
        active = np.arange(len(n)) - first[n] < limit
        idx = tuple(a[order[active]] for a in idx)
    return area, idx


def contributions(patches, positions, s, side=SOURCE, *, units=2048):
    """Group cells by site. All context is observable in the original tile."""
    w = level(side, s)
    if patches.shape != (len(positions), w, w) or positions.shape != (len(patches), 2):
        raise ValueError("misaligned patch grid")
    span = side / s
    n = len(positions)
    origin = np.rint((positions + 0.5) * span).astype(int) - w // 2
    lower = positions * span
    center = patches[:, 2:-2, 2:-2]
    edges = (center == 255) & (
        (patches[:, 1:-3, 2:-2] == 0)
        | (patches[:, 3:-1, 2:-2] == 0)
        | (patches[:, 2:-2, 1:-3] == 0)
        | (patches[:, 2:-2, 3:-1] == 0)
    )
    owner, i, j = np.nonzero(((center > 0) & (center < 255)) | edges)
    i += 2
    j += 2
    pos = origin[owner] + np.column_stack([i, j])
    offset = pos - lower[owner]
    overlap = (np.minimum(offset + 1, span) - np.maximum(offset, 0)).clip(0, 1)
    near = ((offset + 1 >= -0.15) & (offset <= span + 0.15)).all(1) & (
        overlap.max(1) > 0
    )
    owner, i, j, pos, overlap, offset = (
        x[near] for x in (owner, i, j, pos, overlap, offset)
    )
    view = np.lib.stride_tricks.sliding_window_view(patches, (5, 5), axis=(1, 2))
    box = view[owner, i - 2, j - 2].reshape(len(owner), 25).astype(np.int16)
    v = box[:, 12]
    frac = np.where(v == 255, 1.0, v / 256.0)
    full = overlap.prod(1)
    # Full coverage is encoded as 255, unlike the partial cells. Their exact
    # average in 1/256 units serves as the first estimate.
    visible = windows_weighted(patches, origin, lower, span)
    fields = [
        box / 127.5 - 1.0,
        full,
        v == 255,
        2 * np.abs(frac - 0.5),
        np.minimum(frac, 1 - frac) > 0,
    ]
    for k, a, b, c, d in ((0, 7, 17, 11, 13), (1, 11, 13, 7, 17)):
        sharp, cont, err = segment(
            pos[:, k],
            frac,
            box[:, a] > box[:, b],
            lower[owner, k],
            span,
            s,
            k == 0,
            side,
            units,
        )
        across = overlap[:, 1 - k]
        axis = offset[:, k]
        fields.extend(
            [
                overlap[:, k],
                np.clip(axis, -1, 1),
                np.clip(span - axis - 1, -1, 1),
                sharp * across * 8,
                (sharp - cont) * across * 16,
                cont * across * 8,
                err * 2,
                err < 1e-6,
            ]
        )
    features = np.column_stack(fields).astype(np.float16)
    if features.shape != (len(owner), COLUMNS) or not np.isfinite(features).all():
        raise ValueError("incorrect cell features")
    return features, np.bincount(owner, minlength=n), visible


def windows_weighted(patches, origin, lower, span):
    k = origin[:, :, None] + np.arange(patches.shape[-1]) - lower[:, :, None]
    weights = (np.minimum(k + 1, span) - np.maximum(k, 0)).clip(0, 1)
    area = patches.astype(np.float32) + (patches == 255)
    return np.einsum("nij,ni,nj->n", area, weights[:, 0], weights[:, 1]) / span**2


def blocks(raw, s, idx, *, units=2048):
    side = raw.shape[-1]
    w = level(side, s)
    pad = np.pad(raw, ((0, 0), (w // 2, w // 2), (w // 2, w // 2)))
    views = np.lib.stride_tricks.sliding_window_view(pad, (w, w), axis=(1, 2))
    for start in range(0, len(idx[0]), 2048):
        n, y, x = (a[start : start + 2048] for a in idx)
        pos = np.column_stack([y, x])
        cy, cx = np.rint((pos + 0.5) * (side / s)).astype(int).T
        yield contributions(views[n, cy, cx], pos, s, side, units=units)


def dataset(root, part, s, side=SOURCE):
    cfg = config(root, part, s, side)
    rows, _ = source(root, part)
    dest = location(root, side, s) / part
    dest.mkdir(parents=True, exist_ok=False)
    started = monotonic()
    rng = np.random.default_rng(SEED + s)
    sites = []
    n = m = 0
    file = dest / "features"
    with file.open("xb") as f:
        for i in range(0, len(rows), BLOCK):
            t = Master(IPAMJ, rows[i : i + BLOCK])
            ink = teach(t, side)
            for j, shift in enumerate(cfg["shifts"]):
                raw = translate(ink, shift) if j else ink
                if not i and not np.array_equal(
                    raw[:, 5:-5, 5:-5], labels(t, side, shift, side)[:, 5:-5, 5:-5]
                ):
                    raise ValueError("inconsistent shift")
                area, idx = (
                    select(raw, s, BAND[j], CAP[j], rng)
                    if part == "train"
                    else select(raw, s, 16)
                )
                if not len(idx[0]):
                    continue
                ref = labels(t, s, shift, side)
                target = ref[idx]
                priority = sensitive(windows(ref, idx))
                info = []
                for x, count, weight in blocks(raw, s, idx):
                    x.tofile(f)
                    m += len(x)
                    info.append(np.column_stack([count, weight]))
                n += len(target)
                sites.append(
                    np.column_stack(
                        [
                            np.concatenate(info),
                            target,
                            priority,
                            area[idx],
                            idx[0] + i,
                            np.full(len(target), j),
                        ]
                    )
                )
            if not i % 2048 or i + BLOCK >= len(rows):
                print(
                    s,
                    part,
                    i + len(t.ids),
                    n,
                    m,
                    round(monotonic() - started, 2),
                    flush=True,
                )
    data = dest / "sites.npy"
    np.save(data, np.concatenate(sites).astype(np.float32), allow_pickle=False)
    save_json(
        dest / "manifest.json",
        {
            "config": cfg,
            "rows": len(rows),
            "sites": n,
            "cells": m,
            "features": digest(file),
            "index": digest(data),
        },
    )


def tensors(root, part, s, side=SOURCE):
    dest = location(root, side, s) / part
    cfg = read(dest / "manifest.json")
    file = dest / "features"
    data = dest / "sites.npy"
    if (
        cfg["config"] != config(root, part, s, side)
        or cfg["features"] != digest(file)
        or cfg["index"] != digest(data)
    ):
        raise ValueError("changed source observations")
    y = np.load(data, allow_pickle=False)
    x = np.memmap(file, np.float16, "c", shape=(cfg["cells"], COLUMNS))
    if y.shape != (cfg["sites"], 7) or int(y[:, 0].sum(dtype=np.float64)) != len(x):
        raise ValueError("invalid site ranges")
    return x, y


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("size", type=int, choices=FINE)
    p.add_argument("--side", choices=(256, 512), type=int, default=SOURCE)
    p.add_argument("parts", nargs="+", choices=INPUTS)
    a = p.parse_args()
    for part in a.parts:
        dataset(a.root, part, a.size, a.side)
