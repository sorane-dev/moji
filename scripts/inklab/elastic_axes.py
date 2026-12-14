"""Move strokes of a cubic fragment while protecting their thickness.

The map is separable along the writing axes. Each coordinate is displaced
by an interpolated set of knots. Matching an edge with opposite polarity is
forbidden. Long directional strokes resist changes to the separation of
their two faces. The other intervals can absorb a larger change of spacing.
This step fits to the *predicted* distribution of ink, never the target.
"""

import cv2
import numpy as np
from scipy.linalg import solve

from elastic_curves import Form, polygon, render
from polish import mapping, probe


def imprint(paths, n=128):
    x, flags, ends, *_ = polygon(paths)
    return render(np.rint(x / 0.128) * 0.128, flags, ends, n)


def contact(ink):
    # Unlike a true SDF, the raw logistic prediction can have long
    # uncertain tails. Saturate at two pixels for edge fitting.
    a = (ink.astype("float32") - 127.5) / 255.0
    m = (a > 0.0).astype(np.uint8)
    d = cv2.distanceTransform(m, cv2.DIST_L2, 5) - cv2.distanceTransform(1 - m, cv2.DIST_L2, 5)
    return mapping((d - np.sign(d) * 0.52).clip(-2.5, 2.5) * 0.80 + 0.55 * a)


def interpolate(coords, k):
    q = (coords * (k - 1) / 128.0).clip(0.0, k - 1.00001)
    j = q.astype(np.int32)
    left = (j + 1) - q
    grid = np.eye(k)
    return grid[j] * left[:, None] + grid[j + 1] * (1.0 - left[:, None])


def elasticity(path, x, k):
    # The appearance itself, before any registration, decides which parts
    # of each axis demand nearly rigid joint motion.
    a = path.ink().astype("float32") / 255.0
    spans = np.stack([a.mean(0), a.mean(1)])
    broad = spans.reshape(2, k - 1, -1).mean(-1)
    responsibility = np.clip((broad - 0.09) * 2.0, 0.0, 1.0) ** 1.6
    D = np.diff(np.eye(k), axis=0)
    D2 = np.diff(D, axis=0)
    out = []
    for w in responsibility:
        out.append(0.30 * np.eye(k) + D.T @ ((1.4 + 22.0 * w[:, None]) * D) + 2.5 * (D2.T @ D2))
    return out


def coupled(paths, surface, *, intensity=1.0, knots=33, rounds=4):
    form = Form(paths)
    start = form.x
    A, B = interpolate(start[:, 0], knots), interpolate(start[:, 1], knots)
    hx, hy = elasticity(form, start, knots)
    h = np.zeros((knots * 2, knots * 2))
    h[:knots, :knots] = hx
    h[knots:, knots:] = hy
    h /= intensity
    u, v = form.M @ A, form.M @ B
    _, _, normal, arc = form.geometry(start)
    # At a site where the predictor is blank, there need not be an edge.
    # The contribution then vanishes. The donor stroke is allowed to survive.
    shift = np.zeros(2 * knots)

    def apply(z):
        return start + np.column_stack((A @ z[:knots], B @ z[knots:]))

    for _ in range(rounds):
        pos = form.M @ apply(shift)
        val = probe(surface, pos)
        g = val[:, 1:]
        norms = np.linalg.norm(g, axis=1)
        align = -(normal * g).sum(1) / np.maximum(0.01, norms)
        trust = (np.clip((align - 0.12) * 1.55, 0.0, 1.0) * np.clip(norms * 2.0, 0.0, 1.0)) * arc
        trust /= 1.0 + 0.17 * val[:, 0] ** 2
        j = np.column_stack([u * g[:, 0, None], v * g[:, 1, None]])
        wj = trust[:, None] * j
        proposed = solve(
            h + wj.T @ j, wj.T @ (j @ shift - val[:, 0]), assume_a="pos", check_finite=False
        )
        proposed = proposed.clip(-3.2, 3.2)
        # Prevent inversion of an entire interval even at maximum pressure.
        s = proposed.reshape(2, -1)
        span = np.diff(s, axis=1).min(1)
        s *= np.minimum(1.0, 0.44 * 128.0 / (knots - 1) / np.maximum(-span, 0.01))[:, None]
        shift = 0.22 * shift + 0.78 * proposed
    return form.write(apply(shift)), shift.reshape(2, knots)
