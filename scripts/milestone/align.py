"""Supplement raw IoU with shape comparisons for the exact Noto overlap."""

import csv
import sys
from pathlib import Path

import cv2
import numpy as np
from score import COLUMNS, ENGINES, iou


def normalize(mask):
    # One transform per mask. Never search against the other member of a pair.
    box = cv2.boundingRect(cv2.threshold(mask, 127, 255, cv2.THRESH_BINARY)[1])
    x, y, w, h = box
    if not w or not h:
        raise ValueError("empty input")
    scale = 128 / max(w, h)
    width, height = max(1, round(w * scale)), max(1, round(h * scale))
    left, top = (128 - width) // 2, (128 - height) // 2
    result = np.zeros((128, 128), dtype=bool)
    result[top : top + height, left : left + width] = (
        cv2.resize(
            mask[y : y + h, x : x + w],
            (width, height),
            interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR,
        )
        >= 128
    )
    return result


def run(root):
    cv2.setNumThreads(1)
    pairs = [(e, ref) for e in ENGINES for ref in ("primary", "noto")] + [
        ("primary", "noto")
    ]
    with (root / "aligned.csv").open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            ["index", "kage"] + ["aligned_" + a + "_" + b for a, b in pairs]
        )
        for shard in sorted((root / "scores").glob("*.csv")):
            with shard.open() as f:
                rows = list(csv.DictReader(f))
            indices = [
                i for i, r in enumerate(rows) if all(r[e + "_noto"] for e in ENGINES)
            ]
            if not indices:
                continue
            masks = {}
            for name in COLUMNS:
                file = (
                    root / name / (shard.stem + ".bin")
                    if name in ("legacy", "original")
                    else root / "renders" / f"{shard.stem}-{name}.bin"
                )
                m = np.memmap(
                    file, mode="r", dtype=np.uint8, shape=(len(rows), 256, 256)
                )
                masks[name] = np.stack([normalize(m[i]) for i in indices])
            scores = [iou(masks[a], masks[b]) for a, b in pairs]
            for j, i in enumerate(indices):
                writer.writerow(
                    [rows[i]["index"], rows[i]["kage"], *[v[j] for v in scores]]
                )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
