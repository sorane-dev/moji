"""Learn smooth offsets for KAGE points from matched, OFL Mincho drawings.

Labels are forward displacement, normal expansion and match confidence.
Only source ink enters the model at inference. Coordinates are in a 128 px
em, sampled at the pixel centres of a 32 x 32 control grid. The width is
a suggestion in px per normal, not a request to dilate all strokes.
"""

import argparse
from pathlib import Path

import cv2
import numpy as np
from pan_plan import digest, store
from pan_refine import SIDE, coordinate_grid, data

GRID = 32
BASE = coordinate_grid()


def blur(x, sigma):
    return cv2.GaussianBlur(x, (0, 0), sigma)


def gradient(x):
    gx = cv2.Sobel(x, cv2.CV_32F, 1, 0, ksize=3, scale=0.125)
    gy = cv2.Sobel(x, cv2.CV_32F, 0, 1, ksize=3, scale=0.125)
    return cv2.magnitude(gx, gy)


def labels(a, b):
    def support(x):
        return np.clip(np.rint(blur(x, 1.18) * 350), 0, 255).astype(np.uint8)

    x = a.astype(np.float32) / 255
    y = b.astype(np.float32) / 255
    delta = cv2.calcOpticalFlowFarneback(support(x), support(y), None, 0.5, 3, 17, 4, 5, 1.25, 0)
    delta = blur(delta, 1.9)
    dist = np.linalg.norm(delta, axis=2)
    delta *= np.minimum(1, 6 / np.maximum(0.01, dist))[:, :, None]
    projected = cv2.remap(y, BASE + delta, None, cv2.INTER_LINEAR)
    density = blur(gradient(x), 3.5)
    boundary = blur(gradient(x), 2.6)
    # First-order ink balance after local registration. Smooth over the
    # size of a typical stroke to suppress perpendicular placement errors.
    extra = blur(projected - x, 3.5) / (density + 0.045)
    extra = np.clip(extra, -1.6, 1.6)
    disagreement = blur(np.abs(x - projected), 2.6)
    match = np.clip(1.25 - disagreement * 2.7, 0.1, 1) * np.clip(2 - dist / 4, 0.2, 1)
    confidence = match * np.clip(boundary * 7, 0.035, 1)
    grid = np.dstack((delta, extra, confidence))
    return np.ascontiguousarray(
        cv2.resize(grid, (GRID, GRID), interpolation=cv2.INTER_AREA).transpose(2, 0, 1), dtype="<f4"
    )


def create(out):
    cv2.setNumThreads(1)
    path = out / "train"
    rows, x, y = data(path)
    f = path / "flow.f32"
    sum_sq = np.zeros(4)
    with f.open("wb") as dst:
        for i, (a, b) in enumerate(zip(x, y, strict=True), 1):
            field = labels(a, b)
            if field.shape != (4, GRID, GRID) or not np.isfinite(field).all():
                raise ValueError("invalid field")
            sum_sq += (field**2).mean((1, 2))
            dst.write(field.tobytes())
            if i % 2048 == 0:
                print("labels", i, len(rows), np.sqrt(sum_sq / i), flush=True)
    store(
        f.with_suffix(".json"),
        dict(
            input=digest(path / "pairs.json"),
            rows=len(rows),
            sha=digest(f),
            grid=GRID,
            rms=np.sqrt(sum_sq / len(rows)).tolist(),
            version=cv2.__version__,
        ),
    )


def dense(small, sigma=2.4):
    if small.shape != (3, GRID, GRID):
        raise ValueError("not a local deformation")
    raw = cv2.resize(small.transpose(1, 2, 0), (SIDE, SIDE), interpolation=cv2.INTER_CUBIC)
    return blur(raw, sigma)


def inverse(v):
    # Solve q = p + v(p) for each destination pixel centre.
    grid = BASE - v
    for _ in range(3):
        grid = BASE - cv2.remap(v, grid, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return grid


def raster(x, field, scale=1.0, width=0.0, sigma=2.4):
    smooth = dense(field, sigma)
    source = inverse(smooth[:, :, :2] * scale)
    ink = x.astype(np.float32) / 255
    if width:
        ink = np.clip(ink + gradient(ink) * smooth[:, :, 2] * width, 0, 1)
    img = cv2.remap(ink, source, None, cv2.INTER_CUBIC)
    return np.clip(img * 255 + 0.5, 0, 255).astype(np.uint8)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    create(p.parse_args().out)
