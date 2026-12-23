"""Mark fragile narrow gaps and strokes in the training targets only."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from highres import images
from metrics import save_json
from prepare import digest
from scipy.ndimage import maximum_filter1d, minimum_filter1d


def fragile(target, span):
    """Black and white top hats at the same scale avoid a pure dilation bias."""
    salience = np.zeros_like(target)
    for axis in (-1, -2):
        bright = maximum_filter1d(target, span, axis=axis)
        dark = minimum_filter1d(target, span, axis=axis)
        closing = minimum_filter1d(bright, span, axis=axis)
        opening = maximum_filter1d(dark, span, axis=axis)
        np.maximum(salience, closing - target, out=salience)
        np.maximum(salience, target - opening, out=salience)
    return salience


def generate(folder, size):
    truth = images(folder, "dst", size)
    span = 2 * (size // 64) + 1
    output = folder / f"fragile{size}.raw"
    tmp = output.with_suffix(".tmp")
    weights = np.memmap(tmp, mode="w+", dtype=np.uint8, shape=truth.shape)

    def block(offset):
        cut = slice(offset, offset + 32)
        weights[cut] = fragile(truth[cut], span)

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(block, range(0, len(truth), 32)))
    weights.flush()
    tmp.replace(output)
    save_json(
        output.with_suffix(".json"),
        {
            "span": span,
            "mean": float(weights.mean() / 255),
            "hash": digest(output),
            "teacher": digest(folder / f"dst{size}.raw"),
        },
    )
    print(output, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    args = p.parse_args()
    for side in [128, 256]:
        generate(args.root / "train", side)
