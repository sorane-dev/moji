"""Correct the optical mass and spread *within* a learned design space.

Gradient of a two-point function involves a second sample on *both* sides
of the boundary point. A single dilation cannot generally preserve the
correct weight of vertical stems and horizontal hairlines simultaneously.
"""

import cv2
import numpy as np

from cut_geometry import turn
from cut_motion import outline_info, positive_links
from elastic_curves import render
from family_port import nodes
from family_optics import measure, SHIFTS, SCALE


def sample(mask, coord):
    return cv2.remap(mask, (coord[:, None] - 0.5).astype(np.float32), None, cv2.INTER_LINEAR)[:, 0]


def variation(pos, ink, y):
    # First variations per unit outward motion, before the line element.
    area, u, v, sx, sy, corr = y[:6]
    dx = (pos[:, 0] - u) / sx
    dy = (pos[:, 1] - v) / sy
    a, b = 0.5 * (dx**2 - 1), 0.5 * (dy**2 - 1)
    z = [np.ones(len(pos)), dx * sx, dy * sy, a * sx, b * sy, dx * dy - corr * (1 + a + b)]
    for (x, y0), value in zip(SHIFTS, y[6:], strict=True):
        diff = np.array([x, y0])
        z.append(sample(ink, pos + diff) + sample(ink, pos - diff) - value)
    return np.stack(z) / np.exp(area)


class Constraint:
    def __init__(self, item, basis, quad=6):
        self.item = item
        self.x = item["x"].astype(float)
        self.basis = basis.astype(float)
        self.right = item["adj"][:, 1]
        self.tags, self.ends = outline_info(item)
        geo, adj = item["geo"], item["adj"]
        b, d = nodes(quad)
        slots = np.where(geo[:, 1] > 0, 3, geo[:, 2]).astype(int)
        head = np.arange(len(geo)) - geo[:, 2].astype(int)
        end = adj[:, 3]
        self.edges = np.stack([head, adj[head, 1], adj[end, 0], end], 1)
        self.b = b[slots]
        self.d = d[slots]
        u = self.b @ self.basis.reshape(len(geo), -1)[self.edges]
        self.motion = u.reshape(-1, self.basis.shape[1], 2)

    def jacobian(self, x, ink, y):
        poly = x[self.edges]
        pos = (self.b @ poly).reshape(-1, 2)
        normal = turn((self.d @ poly).reshape(-1, 2)) * self.item["sign"]
        offset = normal * (0.71 / np.linalg.norm(normal, axis=1).clip(1e-5))[:, None]
        visible = (sample(ink, pos - offset) - sample(ink, pos + offset)).clip(0.01, 1)
        pressure = np.einsum("ni,nki->nk", normal, self.motion)
        return (variation(pos, ink, y) * visible) @ pressure

    def predict(self, point):
        ink = render(point, self.tags, self.ends)
        return ink.astype(np.float32) / 255, measure(ink[None])[0]

    def apply(self, design, goal, use="full", damp=0.32, steps=2):
        weights = np.array([1.0, 0.65, 0.65, 0.67, 0.67, 0.33, 0.48, 0.48, 0.46, 0.46])
        if use == "mass":
            weights[1:] = 0
        elif use == "moment":
            weights[6:] = 0
        elif use == "stroke":
            weights[1:6] = 0
        elif use != "full":
            raise ValueError(use)
        weights = weights / SCALE
        beta = design.coefficients
        z = self.basis.transpose(0, 2, 1).reshape(self.x.size, -1)
        # The reference Hessian gives a design-specific price for changing a
        # shared coefficient. Also limit large shifts in this particular glyph.
        reg = damp * (z.T @ z / len(self.x) + 3.2 * design.gram + 0.015 * np.eye(len(beta)))
        theta = beta
        for i in range(steps + 1):
            step = positive_links(self.x, self.right, (z @ theta).reshape(self.x.shape))
            if i == steps:
                return step
            point = self.x + step
            ink, y = self.predict(point)
            mat = weights[:, None] * self.jacobian(point, ink, y)
            diff = (weights * (goal - y)).clip(-5.5, 5.5)
            rhs = mat.T @ diff + reg @ (beta - theta)
            change = np.linalg.solve(mat.T @ mat + reg, rhs)
            size = np.linalg.norm((z @ change).reshape(-1, 2), axis=1).max()
            theta = theta + change * min(0.86, 3.25 / max(0.01, size))
        raise ValueError("invalid iteration count")
