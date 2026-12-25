"""Sample uncertain sites across raster sizes without baking a scale into the encoder."""

import argparse
import time
from pathlib import Path

import numpy as np
from comparison import read
from critical import sensitive, windows
from fidelity import Master
from highres import IPAMJ
from metrics import save_json
from outline import set_origin
from prepare import digest, render
from raster_proxy import master

TRAIN_SIZES = (16, 18, 20, 22, 24, 28, 32, 36, 40, 48, 56, 64, 80, 96, 128, 160, 192)
INTERMEDIATE = (26, 30, 44, 52, 72, 88, 112, 144, 224)
CONTEXT = 20


def reduce_area(raw, s):
    """Exact area averages for integer dimensions, including non-integer ratios."""
    if raw.dtype != np.uint8 or raw.shape[1:] != (256, 256) or not 16 <= s <= 256:
        raise ValueError("need a 256px observation and a 16..256px target")
    left = (np.arange(s) * 256)[:, None]
    grid = (np.arange(256) * s)[None, :]
    weight = np.minimum(left + 256, grid + s) - np.maximum(left, grid)
    kernel = np.maximum(0, weight).astype(np.float32) / 256.0
    return kernel @ raw.astype(np.float32) @ kernel.T


def crops(raw, s, *, limit=None, rng=None):
    area = reduce_area(raw, s)
    band = 20.0 if limit is None else 13.0
    idx = np.nonzero(np.abs(area - 127.5) <= band)
    if limit is not None:
        # Select from the observation, independent of reference coverage.
        critical = sensitive(windows(area, idx))
        close = np.abs(area[idx] - 127.5) <= 5.0
        weights = 1.0 + 2.0 * critical + close
        order = np.lexsort((rng.exponential(size=len(idx[0])) / weights, idx[0]))
        group = idx[0][order]
        starts = np.cumsum(np.bincount(group, minlength=len(raw)))
        index = (
            np.arange(len(order)) < (starts - np.diff(np.r_[0, starts]))[group] + limit
        )
        idx = tuple(item[order[index]] for item in idx)
    n, y, x = idx
    mid = (np.stack((y, x), axis=1) + 0.5) * (256 / s)
    center = np.rint(mid).astype(int)
    edge = CONTEXT // 2
    pad = np.pad(raw, ((0, 0), (edge, edge), (edge, edge)))
    window = np.lib.stride_tricks.sliding_window_view(
        pad, (CONTEXT, CONTEXT), axis=(1, 2)
    )
    patch = window[n, center[:, 0], center[:, 1]]
    # Keep the physical offset to the patch centre instead of a phase id.
    columns = np.stack(
        (
            mid[:, 0] - center[:, 0],
            mid[:, 1] - center[:, 1],
            np.full(len(n), 256 / s),
            area[idx],
        ),
        axis=1,
    )
    return patch, columns.astype(np.float32), idx, area


def teach(source, s):
    # Occasional partial pixels at the outer em are clipped identically.
    set_origin(source.face, s)
    return np.stack([render(source.face, g, s, []) for g in source.gids])


def prepare(root, count, scales, limit):
    rows = master(root, "train")
    if (
        not 0 < count <= min(len(rows), read(root / "phase24.json")["count"])
        or not 1 <= scales <= len(TRAIN_SIZES)
        or limit < 1
    ):
        raise ValueError("expected positive training counts inside the first split")
    folder = root / "scale/train"
    folder.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    rng = np.random.default_rng(133550)
    capacities = {str(s): 0 for s in TRAIN_SIZES}
    with (
        (folder / "patches").open("xb") as x,
        (folder / "observations").open("xb") as y,
    ):
        for i in range(0, count, 64):
            block = rows[i : min(count, i + 64)]
            ref = Master(IPAMJ, block)
            raw = ref.images(256)
            # Balance native and intermediate scales by cycling through one
            # shuffled schedule. Each block uses distinct scales.
            if (i // 64) % len(TRAIN_SIZES) == 0:
                schedule = rng.permutation(TRAIN_SIZES)
            ids = ((i // 64) * scales + np.arange(scales)) % len(schedule)
            for size in schedule[ids]:
                s = int(size)
                samples, meta, idx, _ = crops(raw, s, limit=limit, rng=rng)
                target = teach(ref, s)[idx]
                capacities[str(s)] += len(target)
                samples.tofile(x)
                np.column_stack((meta, target)).astype(np.float32).tofile(y)
            if not (i + 64) % 2048:
                print(
                    "rows",
                    i + 64,
                    "samples",
                    sum(capacities.values()),
                    "seconds",
                    round(time.monotonic() - start, 1),
                    flush=True,
                )
    report = {
        "n": sum(capacities.values()),
        "sizes": capacities,
        "heldout": list(INTERMEDIATE),
        "count": count,
        "limit": limit,
        "context": CONTEXT,
        "scales": scales,
        "font": digest(IPAMJ),
        "training": digest(root / "train/manifest.json"),
        "hashes": {p.name: digest(p) for p in folder.iterdir()},
        "seconds": time.monotonic() - start,
    }
    save_json(folder / "manifest.json", report)
    print("samples", report["n"], capacities, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--count", type=int, default=24576)
    p.add_argument("--scales", type=int, default=6)
    p.add_argument("--limit", type=int, default=24)
    a = p.parse_args()
    prepare(a.root, a.count, a.scales, a.limit)
