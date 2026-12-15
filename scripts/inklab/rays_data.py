"""Represent a pair of native outlines before ever seeing a composed image.

The starting points are from counterform_data.sample, before placement by
a predicted image. There are no target-derived rasters in the features.
"""

from argparse import ArgumentParser
from ctypes import CDLL, c_void_p, c_size_t, c_int
from functools import lru_cache
import json
from pathlib import Path
import subprocess
import tempfile
from time import monotonic

import numpy as np

from counterform_features import graph, measurements
from pieces_data import STYLES
from sources import HERE, ROOT, hash_of

WIDTH = 64


@lru_cache(maxsize=1)
def sampler():
    # Use a private temporary build of the Rust source in this checkout.
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "rays.so"
        subprocess.run(
            [
                "rustc",
                "--edition=2024",
                "--crate-type",
                "cdylib",
                "-O",
                str(HERE / "rays.rs"),
                "-o",
                str(path),
            ],
            check=True,
        )
        obj = CDLL(str(path))
        fn = obj.ray_table
        fn.argtypes = (c_void_p, c_void_p, c_size_t, c_size_t, c_void_p)
        fn.restype = c_int
        return fn


def analytic(x, on, end, slot):
    points = np.require(x, dtype=np.float32, requirements=["C", "A"])
    flags = np.ascontiguousarray(on.astype(np.uint8) + 2 * end.astype(np.uint8))
    if (
        points.shape != (len(points), 2)
        or flags.shape != (len(points),)
        or not 0 < slot < len(points)
    ):
        raise ValueError("two layers are required")
    out = np.empty((len(points), WIDTH), np.float32)
    if (
        sampler()(points.ctypes.data, flags.ctypes.data, len(points), int(slot), out.ctypes.data)
        != 1
    ):
        raise ValueError("invalid contour")
    assert np.isfinite(out).all()
    return np.round(255 * out).clip(0, 255).astype(np.uint8)


def inspect(x, on, end, slot, count, turn, style):
    x = np.asarray(x, np.float32)
    _, f, link = graph(x, on, end)
    return analytic(x, on, end, slot), measurements(x, slot, count, turn, style, f), link


def direct(root, style):
    t = monotonic()
    src = root / "counterform-data" / style
    out = root / "rays-data" / style
    out.mkdir(parents=True, exist_ok=True)
    author = hash_of(src / "config.json")
    cfg = json.loads((src / "config.json").read_text())
    assert cfg["traces"] == hash_of(src / "traces.npz")
    with np.load(src / "traces.npz") as f:
        rows = f["rows"]
        offset = f["offset"]
        p = f["points"]

    def alloc(name, m, dtype):
        return np.lib.format.open_memmap(
            out / (name + ".npy"), mode="w+", dtype=dtype, shape=(len(p), m)
        )

    image = alloc("profile", WIDTH, np.uint8)
    z = alloc("shape", 34, np.float16)
    link = alloc("graph", 5, np.int16)
    k = STYLES.index(style)
    for i, entry in enumerate(rows):
        region = slice(offset[i], offset[i + 1])
        v = p[region]
        args = (v[:, 6:8], v[:, 4] > 0, v[:, 5] > 0, entry[2], entry[5:7], entry[1], k)
        image[region], z[region], link[region] = inspect(*args)
        if i % 2000 == 0:
            print(style, i, len(v), round(monotonic() - t, 1), flush=True)
    for a in (image, z, link):
        a.flush()
    version = dict(
        source=author,
        rays=hash_of(HERE / "rays.rs"),
        files={k: hash_of(out / (k + ".npy")) for k in ("shape", "graph", "profile")},
    )
    (out / "features.json").write_text(json.dumps(version, indent=1) + "\n")
    print(style, len(rows), len(p), version, round(monotonic() - t, 1), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", choices=STYLES, required=True)
    direct(**vars(p.parse_args()))
