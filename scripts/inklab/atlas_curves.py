"""Recover compact splines with corners from learned contour coordinates.

Represent each segment by the positions and tangents at its two ends.
Interior tangents are shared at smooth joins and independent at corners.
The unknowns are fitted jointly around a whole loop with periodic boundary
conditions. The result is a sequence of cubic Bézier segments.
"""

import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.linalg import solve


def directions(x):
    return x / np.maximum(0.0001, np.linalg.norm(x, axis=-1, keepdims=True))


def turns(p, r):
    a = directions(p - np.roll(p, r, axis=0))
    b = directions(np.roll(p, -r, axis=0) - p)
    return np.arccos(np.sum(a * b, 1).clip(-1.0, 1.0))


def knots(p, detail):
    x = gaussian_filter1d(p, 0.57, axis=0, mode="wrap")
    angle = turns(x, 1)
    larger = turns(x, 2)
    peak = np.maximum(angle, 0.78 * larger)
    sharp = (angle + 0.50 * larger > 1.0) & (maximum_filter1d(peak, 3, mode="wrap") == peak)
    # Integrate arc length and turning. Accumulating this measure puts
    # knots near tight bends, with few degrees of freedom on straight runs.
    cost = np.linalg.norm(np.roll(x, -1, axis=0) - x, axis=1) / 15.0
    cost += np.minimum(np.maximum(0.0, angle - 0.015), 0.41) / 1.16
    weight = cost * detail
    start = int(peak.argmax())
    ids = np.flatnonzero(np.roll(sharp, -start))
    ids = np.unique(np.r_[0, ids, len(x)]).astype(int)
    w = np.r_[0.0, np.roll(weight, -start).cumsum()]
    result = set()
    for a, b in zip(ids, ids[1:]):
        count = max(1, min(int(np.ceil(w[b] - w[a])), (b - a) // 3))
        centers = np.interp(np.linspace(w[a], w[b], count + 1)[:-1], w, np.arange(len(w)))
        for q in np.rint(centers).astype(int):
            if q == a or min(q - a, b - q) > 1:
                result.add((q + start) % len(x))
    if len(result) < 4:
        result.update(np.rint(np.arange(4) * len(x) / 4).astype(int))
    return np.array(sorted(result)), sharp


def spline(p, detail=1.0):
    idx, corner = knots(p, detail)
    first = idx[0]
    p = np.roll(p, -first, 0)
    n = len(idx)
    incoming = n + np.arange(n)
    outgoing = incoming.copy()
    separate = corner[idx]
    outgoing[separate] = 2 * n + np.arange(int(separate.sum()))
    m = n * 2 + int(separate.sum())
    idx -= first
    arc = np.r_[0.0, np.cumsum(np.linalg.norm(np.roll(p, -1, axis=0) - p, axis=1).clip(0.015))]
    steps = np.diff(np.r_[idx, len(p)])
    seg = np.repeat(np.arange(n), steps)
    end = (seg + 1) % n
    span = np.diff(arc[np.r_[idx, len(p)]])
    L = span[seg]
    v = (arc[:-1] - arc[idx[seg]]) / L
    u = 1 - v
    # Cubic Hermite basis with physical tangent derivatives.
    A = np.zeros((len(p), m))
    rows = np.arange(len(p))
    A[rows, seg] = u * u * (1 + 2 * v)
    A[rows, end] = v * v * (1 + 2 * u)
    A[rows, outgoing[seg]] = L * u * u * v
    A[rows, incoming[end]] = -L * v * v * u
    weights = (0.8 + 0.2 * np.minimum(3.0, np.diff(arc)))[:, None]
    weights[idx] += np.where(separate, 2.4, 0.05)[:, None]
    normal = A.T @ (weights * A)
    rhs = A.T @ (weights * p)
    # Curvature regularization. Penalize a tangent opposed to its local
    # chord especially where a segment spans fewer than four samples.
    node_no = np.arange(n)
    J = (node_no + 1) % n
    chord = p[idx[J]] - p[idx]
    unit = chord / span[:, None]
    for k in (outgoing, incoming[J]):
        penalty = (0.12 + 0.94 / (steps**1.35)) * np.minimum(3.0, span)
        normal[k, k] += penalty
        rhs[k] += penalty[:, None] * unit
    coeff = solve(normal + np.eye(m) * 1.0e-7, rhs, assume_a="pos", check_finite=False)
    nodes = coeff[:n]
    length = np.linalg.norm(nodes[J] - nodes[node_no], axis=1)

    def handle(k):
        vec = coeff[k]
        d = np.linalg.norm(vec, axis=1)
        return np.minimum(span / 3.0, 0.68 * length / np.maximum(0.001, d))[:, None] * vec

    b = nodes + handle(outgoing)
    c = nodes[J] - handle(incoming[J])
    # Straight segments may be stored as lines only when both fitted
    # handles stay on the chord and inside its projection.
    e = directions(nodes[J] - nodes)
    r = np.stack([-e[:, 1], e[:, 0]], axis=1)
    straight = (
        np.maximum(np.abs(((b - nodes) * r).sum(1)), np.abs(((c - nodes) * r).sum(1))) < 0.085
    )
    controls = [nodes[0]]
    commands = ["moveTo"]
    for j in range(n):
        if straight[j]:
            if j < n - 1:
                controls.append(nodes[j + 1])
                commands.append("lineTo")
        else:
            controls.extend((b[j], c[j], nodes[J[j]]))
            commands.append("curveTo")
    return tuple([*commands, "closePath"]), np.array(controls)


def contours(z, counts, params, detail=1.0):
    raw = (z * np.exp(params[3:5]) + params[1:3]) * 128.0
    return [spline(r, detail) for r in np.split(raw, np.cumsum(counts)[:-1])]
