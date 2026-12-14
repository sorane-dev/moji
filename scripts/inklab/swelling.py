"""Adjust the ink budget of a placed part without changing its point grammar.

First-order shape derivative: the change of black area is the outward
normal displacement integrated along the boundary. A compressed horizontal
axis puts most of the displacement on the two sides of the vertical stems.
Keep coincident tangent and stem coordinates equal in the resulting outline.
"""

import numpy as np
from scipy.linalg import solve

from polish import basis, winding


def line_values(ops, p, sign):
    template = basis(ops, p)
    if template is None:
        return None
    B, T, labels = template
    q = B @ p
    area = sign * 0.5 * np.sum(q[:, 0] * np.roll(q[:, 1], -1) - q[:, 1] * np.roll(q[:, 0], -1))
    wall = 0.5 * np.linalg.norm(np.roll(q, 1, 0) - np.roll(q, -1, 0), axis=1)
    normal = np.stack([T[:, 1], -T[:, 0]], 1) * sign
    normal /= np.maximum(0.00001, np.linalg.norm(normal, axis=1, keepdims=True))
    return area, B, normal, labels, wall


def project(inp, p, amount):
    _, B, N, idx, delta = inp
    m = len(p)
    table = np.eye(idx.max() + 1)[idx]
    first = np.eye(m) - np.roll(np.eye(m), -1, axis=0)
    length = np.linalg.norm(first @ p, axis=-1)
    prior = 0.17 * np.eye(m) + first.T @ ((0.65 + 2.0 / (length + 0.4))[:, None] * first)
    ux, uy = np.split(table, 2)
    h0 = ux.T @ prior @ ux + uy.T @ prior @ uy
    gx, gy = B @ ux, B @ uy
    J = gx * N[:, :1] + gy * N[:, 1:]
    W = delta[:, None] * J
    H = h0 + J.T @ W
    v = solve(H, W.T @ amount, assume_a="pos", check_finite=False)
    return (p + v[idx].reshape(2, -1).T.clip(-2.4, 2.4)).astype("float32")


def place(paths, target, scale, style, strength=0.8):
    sign = winding(paths)
    info = [line_values(ops, p, sign) for ops, p in paths]
    area = sum(v[0] for v in info if v is not None)
    change = strength * (target - area)
    # Near-vertical strokes are thicker in a regular Mincho. Allocate by
    # compression and projected width. Bound both inward and outward travel.
    importance = (np.maximum(0.0, (1.0 - scale) * np.sign(change)) + 0.07) * (
        [1.0, 0.46] if style else [1.0, 1.0]
    )
    shifts = []
    total = 0.0
    for element in info:
        if element is None:
            shifts.append(None)
            continue
        v = element[2] ** 2 @ importance
        shifts.append(v)
        total += v @ element[-1]
    out = []
    for (ops, p), v, amount in zip(paths, info, shifts, strict=True):
        if v is None:
            out.append((ops, p))
            continue
        offset = (amount * change / max(1.0, total)).clip(-0.85, 1.95)
        out.append((ops, project(v, p, offset)))
    return out


def correct(parts, origins, goal, scale, style, strength=1.0, existing=0.0):
    return [
        place(paths, target, v, style, strength if item["from_char"] is None else existing)
        if item["from_char"] is None or existing
        else paths
        for paths, item, target, v in zip(parts, origins, goal, scale, strict=True)
    ]
