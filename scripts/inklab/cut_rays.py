"""Observations across short gaps between native contour segments.

The two edges and the directed coordinate system come from the regular
cut alone. For supervision, measure a signed clearance in a small strip
of the target print after compensating for the body motion on references.
"""

import cv2
import numpy as np
from cut_geometry import turn
from print_data import distance

T = np.array([-15.0, -10.0, -6.0, -3.0, 0.0, 3.0, 6.0, 10.0, 15.0])
R = np.array(
    [
        -18.0,
        -13.0,
        -10.0,
        -7.0,
        -5.0,
        -3.0,
        -2.0,
        -1.0,
        0.0,
        1.0,
        2.0,
        3.0,
        5.0,
        7.0,
        10.0,
        13.0,
        18.0,
    ]
)
IMAGE_DIM = len(T) * len(R)
GEO_DIM = 16


def sample(field, points):
    assert len(points) > 0
    flat = points.reshape(len(points), -1, 2)
    groups = 1 + len(points) // 12000
    return np.vstack(
        [
            cv2.remap(
                field,
                (part - 0.5).astype(np.float32),
                None,
                cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=-6.35,
            )
            for part in np.array_split(flat, groups)
        ]
    )


def observe(info, take):
    center, u, a, b, r = (v[take] for v in info[:5])
    mask = info[5]
    # Orient the strip deterministically. Flipping the opposite sample
    # should produce the same descriptor for an identical interval.
    pick = (u[:, 0] + u[:, 1]) < 0
    u = np.where(pick[:, None], -u, u)
    a, b = np.where(pick[:, None], b, a), np.where(pick[:, None], a, b)
    v = turn(u)
    points = (
        center[:, None, None, :]
        + u[:, None, None, :] * R[:, None]
        + v[:, None, None, :] * T[:, None, None]
    )
    field = distance(mask)
    values = sample(field, points)
    view = np.rint(values.clip(-6.35, 6.35) * 20.0 + 128.0).astype(np.uint8)
    dark = np.full(len(r), mask.mean() / 64.0 - 1.0)

    def dot(x, y):
        return (x * y).sum(1)

    cov = np.c_[
        r,
        u,
        center / 64.0 - 1.0,
        abs(u),
        dot(a, v),
        dot(b, v),
        dot(a, u),
        dot(b, u),
        dark,
        abs(a + b),
        u[:, 0] * u[:, 1],
        dot(a, b),
    ]
    assert cov.shape == (len(r), GEO_DIM)
    return cov.astype(np.float32), view, center, u


def labels(center, u, r, s, field):
    # The opening is possible even when the narrowest part of the
    # white has moved. Measure the largest inscribed diameter along
    # each of three nearby normals, then take the median.
    moved = center + s[2:4] + (center / 64.0 - 1.0) * s[4:6]
    v = turn(u)
    wide = (r * 0.47 + 0.8).clip(1.75, 6.0)
    offsets = wide[:, None, None] * np.linspace(-1.0, 1.0, 17)[None, :, None]
    p = (
        moved[:, None, None, :]
        + u[:, None, None, :] * offsets[:, None, :, :]
        + v[:, None, None, :] * np.array([-0.85, 0.0, 0.85])[:, None, None]
    )
    scan = sample(field, p).reshape(len(r), 3, 17)
    diameter = -2.0 * np.median(scan.min(2), axis=1)
    return diameter.clip(-5.0, 12.0).astype(np.float32)
