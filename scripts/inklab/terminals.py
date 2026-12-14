"""Select a contour vocabulary from the ends of horizontal strokes.

The selector sees 一・三 only. It never receives the family name or any of
the letters used to train the independent classifier for the final audit.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from sources import FACES, ROOT
from print_data import REF, matrix


def tips(mask):
    # Isolate horizontal strokes and estimate the regular band robustly in
    # their central part. Use integrated subpixel ink, not a threshold width.
    count, labels, stats, _ = cv2.connectedComponentsWithStats((mask > 80).astype("uint8"))
    result = []
    for j, (x, y, w, h, n) in enumerate(stats[1:], 1):
        if w < 36 or h > 0.72 * w:
            continue
        a, b = max(0, y - 1), min(len(mask), y + h + 1)
        v = mask[a:b, x : x + w].astype("float32") / 255
        band = v[:, int(0.22 * w) : int(0.68 * w)]
        thick = float(np.median(band.sum(0)))
        if thick < 0.65:
            continue
        width = v.sum(0)
        end = width[int(0.71 * w) :]
        start = width[: int(0.23 * w)]
        flare = np.sort(end)[-3:].mean() - thick
        heel = np.sort(start)[-3:].mean() - thick
        high = (v > 0.38).argmax(0)
        low = len(v) - 1 - (v[::-1] > 0.38).argmax(0)
        core = slice(int(0.22 * w), int(0.68 * w))
        # A rising sloped bar should not count as an outward terminal.
        k = float(np.argmax(end) + int(0.71 * w))
        axis = np.arange(w)[core]
        predicted = np.polyval(np.polyfit(axis, high[core], 1), k)
        lift = predicted - high[int(k)]
        depth = low[int(k)] - np.median(low[core])
        end_mass = np.maximum(end - thick, 0.0).sum()
        result.append(
            [thick, float(flare), float(heel), float(lift), float(depth), float(end_mass)]
        )
    return np.array(result).reshape(-1, 6)


def signature(refs):
    assert REF[:2] == "一三"
    signals = np.concatenate([tips(m) for m in refs[:2, ..., 0]])
    if not len(signals):
        return None
    return np.median(signals, 0)


def shape(refs):
    data = signature(refs)
    if data is None:
        return None
    _, e, h, length_signal, d, m = data
    # Scale in pixels of the 128-pixel em. No division by stem thickness:
    # an accessibility face can have a heavy horizontal AND a terminal.
    return np.array([max(0.0, e), max(0.0, e - h), np.clip(length_signal, -1, 13), np.sqrt(m)])


def choose(support, refs):
    a, b = [shape(support[:, i]) for i in range(2)]
    z = shape(refs)
    if z is None or a is None or b is None:
        return None
    d = b - a
    level = float((z - a) @ d / max(0.001, d @ d))
    return level


def audit(root):
    rows = {}
    sources = np.stack([matrix(root, t)[: len(REF)] for t in FACES["content"]], 1)
    for split in ["content", "train", "val", "test", "final"]:
        for name in FACES[split]:
            v = matrix(root, name)[: len(REF)]
            values = signature(v)
            flag = choose(sources, v)
            rows[name] = dict(
                score=flag, bands=None if values is None else values.tolist(), split=split
            )
            print(
                name,
                round(flag, 3) if flag is not None else None,
                None if values is None else np.round(values[:4], 2),
            )
    folder = root / "terminals"
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "responses.json").write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    audit(**vars(parser.parse_args()))
