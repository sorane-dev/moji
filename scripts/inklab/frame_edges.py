"""Learn what should move at a horizontal, vertical, curved or exposed edge.

A correspondence is a soft observation of a signed normal motion. Labels are
obtained from OTHER training glyphs with an automatically isolated interior.
At inference no reference interior or target image is queried.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial import cKDTree

from cubic import Contours, map_box, samples
from frame_data import mask, rectangle
from frame_fit import load_frames, read_frame, extent, area
from pieces_data import STYLES
from polish import winding
from sources import ROOT, FACES, fonts
from swelling import line_values

OFFSETS = np.array(
    [
        -20,
        -15,
        -11,
        -8,
        -6,
        -4.5,
        -3.5,
        -2.5,
        -1.5,
        -0.85,
        0.85,
        1.7,
        2.7,
        4.0,
        5.5,
        7.5,
        10,
        14,
        20,
    ],
    np.float32,
)


def geometry(paths):
    sign = winding(paths)
    data = [line_values(ops, p, sign) for ops, p in paths]
    pts = np.vstack([m[1] @ p for (ops, p), m in zip(paths, data) if m is not None])
    normals = np.vstack([m[2] for m in data if m is not None])
    weight = np.concatenate([m[4] for m in data if m is not None])
    return data, pts, normals, weight


def encode(pts, normals, inner, outer, scale, style):
    # Sample both sides of the curve. A point with no ink in the next
    # eighteen units and one facing an adjacent stem are different cases.
    theta = np.column_stack([-normals[:, 1], normals[:, 0]])
    source = mask(samples(inner), 256).astype(np.float32) / 255.0
    outside = mask(samples(outer), 256).astype(np.float32) / 255.0
    probe = pts[:, None] + normals[:, None] * OFFSETS[None, :, None]

    def read(image, uv):
        return cv2.remap(
            image,
            (uv * 2 - 0.5).astype("float32"),
            None,
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
        )

    center = read(source, probe)
    left = read(source, probe + theta[:, None] * 4)
    right = read(source, probe - theta[:, None] * 4)
    near = read(outside, probe[:, 10:])
    # Signed distance to the exterior of the *insert*, in tangent coordinates.
    box = rectangle(pts)
    rel = ((pts - box[:2]) / extent(box) - 0.5) * 2
    size = 1.0 - np.asarray(scale)
    dense = source.mean() * 128**2 / extent(box).prod()
    global_desc = np.broadcast_to([*size, style, dense], (len(pts), 4))
    flat = np.column_stack(
        [
            (pts - 64) / 50,
            rel,
            rel**2,
            rel * normals,
            normals,
            np.abs(normals),
            normals.prod(1),
            normals**2 @ size,
            global_desc,
            center,
            (left + right) * 0.5,
            (left - right) * 0.5,
            near,
        ]
    )
    return flat.astype("float32")


def labels(points, normals, controls):
    _, q, m, _ = geometry(controls)
    # Local tangent projection and orientation test against the closest
    # compatible training boundary. Unsupported correspondences are unlabelled.
    distance, k = cKDTree(q).query(points, k=min(6, len(q)))
    if k.ndim == 1:
        k = k[:, None]
    offset = q[k] - points[:, None]
    projection = (m[k] * normals[:, None]).sum(2)
    travel = (offset * normals[:, None]).sum(2)
    along = np.sum(offset * offset, 2) - travel**2
    value = 5.5 * np.square(1 - projection) + 0.3 * travel**2 + along
    best = value.argmin(1)
    i = np.arange(len(k))
    shift = travel[i, best]
    weight = np.clip((projection[i, best] - 0.36) * 2.2, 0.0, 1.0) * np.exp(
        -np.maximum(along[i, best], 0.0) * 0.68
    )
    weight *= np.clip(2.2 - 0.38 * np.abs(shift), 0.0, 1.0)
    return np.column_stack((shift, weight)).astype("float32")


def task(job):
    root, style = job
    data = load_frames(root, style)
    s = STYLES.index(style)
    font = Contours(fonts(root)[FACES["content"][s]])
    X = []
    Y = []
    chars = []
    ids = []
    for label, group in data.items():
        for row in group["cases"]:
            quality = np.clip((row["inner_score"] - 0.52) / 0.34, 0.0, 1.0) * np.clip(
                (row["similarity"] - 0.2) / 0.42, 0.0, 1.0
            )
            if quality < 0.03:
                continue
            source = font.read(row["inside"])
            full = font.read(row["letter"])
            inner = [p for i, p in enumerate(full) if i not in row["rings"]]
            shell = read_frame(font, row)
            old = rectangle(np.vstack(samples(source)))
            goal = np.array(row["box"])
            scale = extent(goal) / extent(old)
            ratio = area(samples(inner)) / area(samples(source))
            if min(scale) < 0.27 or max(scale) > 1.55 or ratio > 1.3 or ratio < 0.22:
                continue
            placed = map_box(source, goal, old)
            _, p, n, w = geometry(placed)
            x = encode(p, n, placed, shell, scale, s)
            y = labels(p, n, inner)
            y[:, 1] *= np.clip(w, 0.03, 1.5) * quality
            X.append(x)
            Y.append(y)
            ids.append(np.full(len(x), len(chars), "int32"))
            chars.append(row["letter"])
        print(style, label, len(X), flush=True)
    font.close()
    x, y = np.vstack(X), np.vstack(Y)
    print(style, x.shape, round(float(y[:, 1].sum())), np.median(abs(y[:, 0])))
    np.savez(
        root / "frames" / (style + "-edges.npz"), x=x, y=y, index=np.concatenate(ids), chars=chars
    )


def run(root):
    with ProcessPoolExecutor(max_workers=2) as ex:
        list(ex.map(task, [(root, name) for name in STYLES]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))
