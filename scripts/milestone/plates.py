"""Make lossless review sheets. Public proof tiles contain only the selected ink."""

import csv
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


def planes(root, n, parts):
    for name in parts:
        if name == "selected":
            path = root / "scores" / f"{n:03}.bin"
        elif name in ("legacy", "original"):
            path = root / name / f"{n:03}.bin"
        else:
            path = root / "renders" / f"{n:03}-{name}.bin"
        yield np.fromfile(path, np.uint8).reshape(-1, 256, 256)


def plates(root, n):
    masks = list(
        planes(
            root,
            n,
            ("primary", "noto", "original", "legacy", "standard", "fitted", "selected"),
        )
    )
    count = len(masks[0])
    assert all(len(v) == count for v in masks)
    with (root / "scores" / f"{n:03}.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert count == len(rows)
    thumb = np.full((2048, 2048), 255, np.uint8)
    for i, ink in enumerate(masks[-1]):
        y, x = divmod(i, 16)
        thumb[y * 128 : (y + 1) * 128, x * 128 : (x + 1) * 128] = 255 - cv2.resize(
            ink, (128, 128), interpolation=cv2.INTER_AREA
        )
    Image.fromarray(thumb).point(lambda p: 255 if p >= 128 else 0, mode="1").save(
        root / "public" / "proof" / f"{n}.png"
    )
    for j in range(0, count, 8):
        tile = np.full((2048, len(masks) * 256), 255, np.uint8)
        for i, ink in enumerate(masks):
            strip = ink[j : j + 8].reshape(-1, 256)
            tile[: len(strip), i * 256 : (i + 1) * 256] = 255 - strip
        file = root / "site" / "tiles" / f"{n * 32 + j // 8}.png"
        if not cv2.imwrite(str(file), tile, [cv2.IMWRITE_PNG_COMPRESSION, 1]):
            raise OSError(file)
    print(n, flush=True)


def run(root, start=0, end=275):
    (root / "site" / "tiles").mkdir(parents=True, exist_ok=True)
    (root / "public" / "proof").mkdir(parents=True, exist_ok=True)
    for n in range(start, end):
        plates(root, n)


if __name__ == "__main__":
    run(Path(sys.argv[1]), *map(int, sys.argv[2:]))
