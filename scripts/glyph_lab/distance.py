"""Encode a truncated signed distance field for the training labels only."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from metrics import load
from scipy.ndimage import distance_transform_edt


def encode(image):
    mask = image >= 128
    distance = distance_transform_edt(mask) - distance_transform_edt(~mask)
    distance -= np.sign(distance) * 0.5
    # Preserve the original subpixel phase on partially covered pixels.
    edge = (image > 0) & (image < 255)
    distance[edge] = image[edge] / 255.0 - 0.5
    return np.clip(127.5 + 32 * distance, 0, 255).round().astype(np.uint8)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("data", type=Path)
    args = p.parse_args()
    images = load(args.data, "dst")
    with (
        ProcessPoolExecutor(max_workers=6) as pool,
        (args.data / "sdf.raw").open("wb") as f,
    ):
        for a in pool.map(encode, images, chunksize=32):
            f.write(a.tobytes())


if __name__ == "__main__":
    main()
