"""Unhinted small-size regression from native image patches.

A site is a border pixel on a remote sampling grid. A view is exactly a crop
of the sole supplied image. Integer translation augmentation changes the
relative phase of the two pixel grids, with the same displacement passed to
the label renderer in 26.6 units. No small reference participates in locating
a site. Keep labels and image observations in different files.
"""

import argparse
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from cell_data import labels, select, source, translate
from comparison import read
from critical import RING, sensitive, windows
from fidelity import Master
from highres import IPAMJ
from metrics import save_json
from prepare import digest
from scale_data import teach

SIDE = 512
GROUP = "micro"
SMALL = (24, 48)
WIDTH = {24: 32, 48: 20}
SEED = 871105
SHIFTS = ((0, 0), (2, -3), (-3, 1), (4, 5), (-5, -4))
CHUNK = 64
TRAIN_BAND = 6
CAP = 15
TEST_BAND = 14


def crops(raw, idx, s):
    if (
        s not in SMALL
        or len(idx) != 3
        or raw.dtype != np.uint8
        or raw.shape != (len(raw), SIDE, SIDE)
        or any(a.shape != idx[0].shape for a in idx)
    ):
        raise ValueError("invalid site coordinates")
    n, y, x = idx
    if (
        np.any(n < 0)
        or np.any(n >= len(raw))
        or any(np.any((p < 0) | (p >= s)) for p in (x, y))
    ):
        raise ValueError("patch outside grid")
    width = WIDTH[s]
    extra = width // 2
    frame = np.pad(raw, ((0, 0), (extra, extra), (extra, extra)))
    view = np.lib.stride_tricks.sliding_window_view(frame, (width, width), axis=(1, 2))
    pos = np.stack([y, x], axis=1)
    center = np.rint((pos + 0.5) * (SIDE / s)).astype(int)
    return view[n, center[:, 0], center[:, 1]], pos


def exact(patches, pos, s):
    span = SIDE / s
    center = np.rint((pos + 0.5) * span)
    offset = (center - pos * span - WIDTH[s] // 2)[:, :, None] + np.arange(WIDTH[s])
    overlap = ((offset + 1).clip(0, span) - offset.clip(0, span)) / span
    full = patches.astype(np.float32) + (patches == 255)
    return np.einsum("bij,bi,bj->b", full, overlap[:, 0], overlap[:, 1]).astype(
        np.float32
    )


def description(root, part, s):
    if s not in SMALL or part not in ("train", "cal_train", "cal_validation"):
        raise ValueError("invalid grid or cohort")
    return {
        "grid": s,
        "source": source(root, part)[1],
        "font": digest(IPAMJ),
        "version": list(ft.version()),
        "part": part,
        "width": WIDTH[s],
        "seed": SEED,
        "batch": CHUNK,
        "band": TRAIN_BAND,
        "limit": CAP,
        "validation_band": TEST_BAND,
        "translations": [list(v) for v in (SHIFTS if part == "train" else SHIFTS[:1])],
    }


def folder(root, part, s):
    return root / GROUP / str(s) / part


def build(root, part, scales):
    start = monotonic()
    rows, _ = source(root, part)
    configs = {s: description(root, part, s) for s in scales}
    train = part == "train"
    modes = SHIFTS if train else SHIFTS[:1]
    rng = {s: np.random.default_rng(SEED + s) for s in scales}
    counts = {s: 0 for s in scales}
    for s in scales:
        store = folder(root, part, s)
        store.mkdir(parents=True, exist_ok=False)
        for name in ("patches", "queries", "labels"):
            (store / name).touch(exist_ok=False)
    for i in range(0, len(rows), CHUNK):
        teacher = Master(IPAMJ, rows[i : i + CHUNK])
        ink = teach(teacher, SIDE)
        for j, shift in enumerate(modes):
            raw = translate(ink, shift) if j else ink
            if not i and not np.array_equal(
                raw[:, 6:-6, 6:-6], labels(teacher, SIDE, shift, SIDE)[:, 6:-6, 6:-6]
            ):
                raise ValueError("incorrect translation")
            for s in scales:
                if train:
                    _, idx = select(raw, s, TRAIN_BAND, CAP, rng[s])
                else:
                    _, idx = select(raw, s, TEST_BAND)
                if not len(idx[0]):
                    continue
                tiles, pos = crops(raw, idx, s)
                area = exact(tiles, pos, s)
                query = np.column_stack([pos, area, idx[0] + i, np.full(len(pos), j)])
                ref = labels(teacher, s, shift, SIDE)
                near = windows(ref, idx)
                isolated = (near[:, RING] < 128).all(1) & (near[:, 4] >= 128)
                target = np.column_stack([ref[idx], sensitive(near), isolated]).astype(
                    np.uint8
                )
                for name, data in (
                    ("patches", tiles),
                    ("queries", query.astype("<f4")),
                    ("labels", target),
                ):
                    with (folder(root, part, s) / name).open("ab") as f:
                        data.tofile(f)
                counts[s] += len(tiles)
        if not i % (CHUNK * 20) or i + CHUNK >= len(rows):
            print(
                part,
                i + len(teacher.ids),
                counts,
                round(monotonic() - start, 2),
                flush=True,
            )
    for s in scales:
        dest = folder(root, part, s)
        save_json(
            dest / "index.json",
            {
                "config": configs[s],
                "glyphs": len(rows),
                "sites": counts[s],
                "files": {
                    name: digest(dest / name)
                    for name in ("patches", "queries", "labels")
                },
            },
        )


def load(root, part, s):
    p = folder(root, part, s)
    doc = read(p / "index.json")
    n = doc["sites"]
    if doc["config"] != description(root, part, s) or n <= 0:
        raise ValueError("changed micro dataset")
    result = []
    for name, dtype, shape in (
        ("patches", "u1", (n, WIDTH[s], WIDTH[s])),
        ("queries", "<f4", (n, 5)),
        ("labels", "u1", (n, 3)),
    ):
        if (
            digest(p / name) != doc["files"][name]
            or (p / name).stat().st_size != np.prod(shape) * np.dtype(dtype).itemsize
        ):
            raise ValueError("stale site images or labels")
        result.append(np.memmap(p / name, dtype, "r", shape=shape))
    return tuple(result)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("parts", nargs="+", choices=("train", "cal_train", "cal_validation"))
    p.add_argument("--scales", nargs="+", type=int, choices=SMALL, default=SMALL)
    a = p.parse_args()
    for part in a.parts:
        build(a.root, part, a.scales)
        for size in a.scales:
            load(a.root, part, size)
