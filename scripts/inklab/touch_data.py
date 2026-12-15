"""Observe local cuts of ink from two distances, at the boundary crossings.

The training script only gets the patches. It never sees an outline, the
location in the em, the kanji identity, or any kana. Face order is shared
with the kana transfer experiments, and development is on separate kanji.
"""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from kana_data import SEQUENCE, PANEL
from panel_context import write, read_json
from print_data import indices, matrix, coverage
from sources import CHARS, ROOT, hash_of

COUNT = 96
DIM = 128
GRID = np.stack(np.meshgrid(np.arange(8) - 3.5, np.arange(8) - 3.5), axis=-1).reshape(-1, 2)
OFFSETS = np.vstack([GRID * 1.25, GRID * 3.5]).astype("float32")
DOMAIN = "touch"


# A series is the identity shared by its distributed weight cuts. Some
# contain one cut. Separate series by the same maker are retained.
def series(name):
    return name.split("-")[0].split("[")[0]


def dictionary(faces):
    labels = list(dict.fromkeys(map(series, faces)))
    return labels, [labels.index(series(face)) for face in faces]


def crossing(y, vertical):
    a = y.T if vertical else y
    ink = a >= 128
    j, i = np.nonzero(ink[:, 1:] != ink[:, :-1])
    v = a[j, i].astype(float)
    q = (127.5 - v) / (a[j, i + 1] - v)
    x = i + q
    return np.column_stack((j, x) if vertical else (x, j))


def gather(image, count=COUNT, scale=1.0):
    dots = np.vstack([crossing(image, False), crossing(image, True)])
    if not len(dots):
        raise ValueError("no visible edge")
    subset = np.floor((np.arange(count) + 0.5) * len(dots) / count).astype(int)
    xy = dots[subset].astype("f")[:, None] + OFFSETS * scale
    return cv2.remap(image, xy, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)


def read(root, key, jitter=False):
    folder = root / DOMAIN
    meta = read_json(folder / "training.json")
    if jitter and key == "train":
        shifted = read_json(folder / "zoom.json")
        assert shifted["source"] == hash_of(folder / "training.json")
        part = shifted["batch"]
        data = folder / "zoom.npy"
    else:
        part = meta["batches"][key]
        data = folder / (key + ".npy")
    assert meta["cuts"] == PANEL["train"] and hash_of(data) == part["sha"]
    return np.load(data, mmap_mode="r"), meta, part["text"]


def one(task):
    root, face, text, output, j, seed = task
    rng = np.random.default_rng([148091, j])
    cv2.setNumThreads(1)
    x = matrix(root, face)
    a = np.load(output, mmap_mode="r+")
    for i, k in enumerate(indices(text)):
        scale = 1.0
        if seed:
            zoom = rng.uniform(-0.74, 0.61) if rng.random() < 0.85 else 0.0
            jitter = rng.uniform(-0.28, 0.28, (COUNT, 1, 1))
            scale = np.exp(zoom + jitter).astype("f")
        a[j, i] = gather(x[k, :, :, 0], scale=scale)
    return face


def generate(root, jobs, zoom):
    dest = root / DOMAIN
    dest.mkdir(exist_ok=True)
    faces = PANEL["train"]
    mask = coverage(root, faces).all(0)
    labels, group = dictionary(faces)
    meta = dict(
        cuts=faces,
        series=labels,
        group=group,
        count=COUNT,
        sources=hash_of(root / "fields/index.json"),
        batches={},
    )
    start = monotonic()
    for split in ["train"] if zoom else ["train", "val"]:
        u = CHARS[split]
        text = "".join(c for c, ok in zip(u, mask[indices(u)], strict=True) if ok)
        assert not set(text) & set(SEQUENCE)
        file = dest / ("zoom.npy" if zoom else split + ".npy")
        x = np.lib.format.open_memmap(file, "w+", np.uint8, (len(faces), len(text), COUNT, DIM))
        del x
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            tasks = [(root, face, text, file, j, zoom) for j, face in enumerate(faces)]
            for i, face in enumerate(pool.map(one, tasks)):
                if (i + 1) % 4 == 0:
                    print(split, i + 1, face, len(text), round(monotonic() - start, 1), flush=True)
        meta["batches"][split] = dict(text=text, sha=hash_of(file))
    if zoom:
        assert (
            meta["batches"]["train"]["text"]
            == read_json(dest / "training.json")["batches"]["train"]["text"]
        )
        write(
            dest / "zoom.json",
            dict(source=hash_of(dest / "training.json"), batch=meta["batches"]["train"]),
        )
    else:
        write(dest / "training.json", meta)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--zoom", action="store_true")
    a = p.parse_args()
    generate(a.root, a.jobs, a.zoom)
