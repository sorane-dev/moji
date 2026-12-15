"""Local geometry for learning changes of cut from two unregistered fonts.

Use only the static input outline here. No compatible master, weight
coordinate, point correspondence to the other cut, or glyph ID.
"""

import cv2
import numpy as np

from counterform_features import graph
from elastic_curves import polygon, render

OFFSETS = np.array(
    [-24.0, -16.0, -10.0, -6.0, -4.0, -2.0, -1.0, 0.0, 1.0, 2.0, 4.0, 6.0, 10.0, 16.0, 24.0],
    np.float32,
)
ALONG = np.array([0.13, 0.50, 0.87], np.float32)
PATCH = np.array([-10.0, -5.0, -2.0, 0.0, 2.0, 5.0, 10.0], np.float32)
RELATIVE = np.stack(np.meshgrid(PATCH, PATCH), axis=2).reshape(-1, 2)
DIM = 51
VIEWS = len(RELATIVE) + len(ALONG) * len(OFFSETS)


def unit(x):
    sizes = np.linalg.norm(x, axis=-1, keepdims=True)
    return x / np.maximum(0.005, sizes)


def turn(t):
    return np.stack([t[..., 1], -t[..., 0]], -1)


def miter(x, left, right, sign):
    # Per-point vectors for unit, horizontal and vertical growth of the
    # design. Preserve straight strokes at corners by solving both normal
    # constraints in the tangent plane, limiting very acute tips.
    u = sign * turn(unit(x - x[left]))
    v = sign * turn(unit(x[right] - x))
    bad = np.sum(u * u, 1) < 0.3
    u[bad] = v[bad]
    bad = np.sum(v * v, 1) < 0.3
    v[bad] = u[bad]
    a, b = (u + v) * 0.5, (u - v) * 0.5

    def length(z):
        return np.sum(z * z, -1, keepdims=True)

    n = a / np.maximum(0.24, length(a))
    other = b / np.maximum(0.02, length(b))
    h = (u[:, :1] ** 2 + v[:, :1] ** 2) * 0.5
    mix = (u[:, :1] ** 2 - v[:, :1] ** 2) * 0.5
    wh = n * h + other * mix
    return np.stack([wh, n - wh], axis=1), u, v


def cubic(t):
    q = 1.0 - t
    return (
        np.stack([q**3, 3 * t * q * q, 3 * t * t * q, t**3], -1),
        3 * np.stack([-q * q, q * q - 2 * t * q, 2 * t * q - t * t, t * t], -1),
    )


def prepare(paths):
    x, tag, end, _, _, take = polygon(paths)
    x = np.asarray(x, np.float32)
    if len(x) > 4096 or not np.isfinite(x).all():
        raise ValueError("invalid point array")
    n = len(x)
    endmark = np.zeros(n, bool)
    endmark[end] = True
    on = tag == 1
    u, f, index = graph(x, on, endmark)
    left, right, first, after, loop = index.T
    # Integrate the signed area  1/2 integral (x dy - y dx) by a
    # three point Gauss rule. A cubic gives at most degree five.
    t, w = np.polynomial.legendre.leggauss(3)
    b, d = cubic((t + 1) * 0.5)
    pos = b @ u[on]
    area = 0.25 * ((pos * turn(d @ u[on])).sum(-1) @ w).sum()
    if abs(area) < 1.0e-3:
        raise ValueError("empty shape")
    sign = np.float32(np.sign(area))
    base, s, r = miter(x, left, right, sign)
    b, d = cubic(ALONG)
    pos = b @ u
    grad = unit(d @ u)
    tangent = grad.reshape(n, -1)
    across = pos[:, :, None, :] + sign * turn(grad)[:, :, None, :] * OFFSETS[:, None]
    around = x[:, None] + RELATIVE[None, :, :]
    sites = np.concatenate([around, across.reshape(n, -1, 2)], axis=1).astype(np.float32) - 0.5
    img = render(x, tag, end)
    view = cv2.remap(img, sites, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    mid = (x.max(0) + x.min(0)) * 0.5
    span = (x.max(0) - x.min(0)).clip(4.0)
    start = (np.arange(n) == 0) | np.roll(endmark, 1)
    lo = np.minimum.reduceat(x, np.flatnonzero(start), axis=0)[loop - 1]
    hi = np.maximum.reduceat(x, np.flatnonzero(start), axis=0)[loop - 1]
    size = np.maximum(1.0, hi - lo)
    z = np.column_stack(
        [
            f,
            x / 64.0 - 1,
            (x - mid) / span * 2,
            np.broadcast_to(span / 64.0 - 1, x.shape),
            (x - (hi + lo) * 0.5) * 2 / size,
            np.log1p(size) * 0.5 - 1.4,
            s,
            r,
            (s * r).sum(1),
            (s * turn(r)).sum(1),
            tangent,
            np.full(n, sign),
            np.full(n, min(1.0, img.mean() / 80.0)),
            base.reshape(n, 4),
            np.full(n, min(1.0, np.log1p(n) / 5.0 - 1.0)),
        ]
    )
    assert z.shape == (n, DIM), z.shape
    assert view.shape == (n, VIEWS)
    assert np.isfinite(z).all()
    return dict(
        x=x,
        geo=z.astype(np.float32),
        adj=index[:, :4].astype(np.int32),
        view=view,
        base=base,
        sign=float(sign),
        take=take,
        img=img,
        area=abs(float(area)),
        on=on,
    )


def paths_from(origin, paths, xy):
    return [(ops, xy[g]) for (ops, _), g in zip(paths, origin["take"], strict=True)]
