"""Constrained, image-guided refinement of Bézier control points.

Use only the *generated* edge field for an unobserved glyph. Sample the actual
curves at roughly one observation per pixel. Keep the direction of straight
axis-aligned stems exact. The positions and smoothness of the donor act as a
prior when ink is missing or the wrong side of a stem is nearby.
"""

import cv2
import numpy as np
from scipy.linalg import solve


def basis(ops, p):
    k = 0
    samples = []
    tangents = []
    groups = np.tile(np.arange(len(p)), (2, 1))
    for op in ops[1:]:
        cubic = op == "curveTo"
        end = k + 3 if cubic else k + 1 if op == "lineTo" else 0
        indexes = [k, k + 1, k + 2, end] if cubic else [k, end]
        v = p[indexes]
        length = np.linalg.norm(np.diff(v, axis=0), axis=-1).sum()
        if length < 0.015:
            k = end
            continue
        # Coincident controls at a vertical/horizontal tangent move together.
        for i, j in zip(indexes, indexes[1:]):
            for xy in range(2):
                if abs(p[i, xy] - p[j, xy]) < 0.02:
                    groups[xy, groups[xy] == groups[xy, j]] = groups[xy, i]
        n = max(3 if cubic else 1, min(96, int(length + 1)))
        u = (np.arange(n) + 0.5) / n
        a = 1 - u
        if cubic:
            b = np.stack([a**3, 3 * a * a * u, 3 * a * u * u, u**3], 1)
            d = np.stack([-3 * a * a, 3 * a * a - 6 * a * u, 6 * u * a - 3 * u * u, 3 * u * u], 1)
        else:
            b = np.stack([a, u], 1)
            d = np.broadcast_to([-1.0, 1.0], (n, 2))
        s = np.zeros((n, len(p)))
        s[:, indexes] = b
        samples.append(s)
        tangents.append(d @ v)
        k = end
    if not samples:
        return None
    labels = np.unique((groups + np.arange(2)[:, None] * len(p)).ravel(), return_inverse=True)[1]
    return np.concatenate(samples), np.concatenate(tangents), labels


def mapping(field):
    # Sobel on a lightly band-limited edge response to suppress pixel-phase noise.
    v = cv2.GaussianBlur(np.asarray(field, "float32"), (5, 5), 0.66)
    grad = [cv2.Sobel(v, cv2.CV_32F, dx, 1 - dx, scale=0.125, ksize=3) for dx in [1, 0]]
    return np.stack([v, *grad], 2)


def probe(image, p):
    u = (p - 0.5).clip(0.0001, 126.9999)
    x, y = u.astype(int).T
    a, b = (u - np.stack([x, y], 1)).T[:, :, None]
    return (image[y, x] * (1 - a) + image[y, x + 1] * a) * (1 - b) + (
        image[y + 1, x] * (1 - a) + image[y + 1, x + 1] * a
    ) * b


def winding(paths):
    areas = []
    for _, p in paths:
        q = np.roll(p, -1, axis=0)
        areas.append(np.sum(p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]))
    return 1.0 if areas[np.argmax(np.abs(areas))] > 0 else -1.0


def refine_ring(ops, p, field, sign, rigidity, iterations=3):
    res = basis(ops, p)
    if res is None:
        return p
    B, T, labels = res
    m = len(p)
    dim = labels.max() + 1
    # In the coordinate domain, the reduction merges exactly shared coordinates.
    table = np.eye(dim)[labels]
    # Smooth adjacent displacements along each curve. Penalize short elements
    # more, since their relative orientation changes rapidly.
    first = np.eye(m) - np.roll(np.eye(m), -1, axis=0)
    length = np.linalg.norm(first @ p, axis=1)
    prior = rigidity * (np.eye(m) + first.T @ ((1.0 + 30 / (length + 3))[:, None] * first))
    h0 = sum(U.T @ prior @ U for U in np.split(table, 2))
    normal = np.stack([-T[:, 1], T[:, 0]], -1) * sign
    normal /= np.maximum(1.0e-6, np.linalg.norm(normal, axis=1, keepdims=True))
    z = np.zeros(dim)
    Lx, Ly = [B @ U for U in np.split(table, 2)]
    for i in range(iterations):
        current = p + z[labels].reshape(2, -1).T
        q = B @ current
        v = probe(field, q)
        g = v[:, 1:]
        length = np.linalg.norm(g, axis=-1)
        align = (normal * g).sum(1) / np.maximum(0.001, length)
        # Reject evidence for an opposite face of the same stroke.
        w = np.clip((align + 0.02) * 1.45, 0, 1) * np.clip(length * 1.45, 0, 1)
        w /= 1 + (v[:, 0] / 1.8) ** 2
        J = Lx * g[:, :1] + Ly * g[:, 1:]
        R = w[:, None] * J
        h = h0 + R.T @ J
        rhs = R.T @ (J @ z - v[:, 0])
        candidate = solve(h, rhs, assume_a="pos", check_finite=False).clip(-2.4, 2.4)
        z = 0.18 * z + 0.82 * candidate
    return (p + z[labels].reshape(2, -1).T).astype("float32")


def refine(paths, surface, rigidity=1.3):
    sign = winding(paths)
    return [(ops, refine_ring(ops, p, surface, sign, rigidity)) for ops, p in paths]
