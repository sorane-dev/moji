"""Replace one short terminal without moving its two shoulders.

Compute sub-arcs of the original cubic exactly. Fit a fresh open curve
with fixed contacts and their actual tangent directions. Replacing a cap
can add new knots and corners; no part outside the splice is re-fitted.
"""

import numpy as np

from cap_data import canonical
from cap_survey import length, unit, dot


def point(p, t):
    x = t % len(p)
    i = int(x)
    a, b, c = p[i]
    d = p[(i + 1) % len(p), 0]
    t = x - i
    s = 1.0 - t
    q = (s**3) * a + 3 * s * s * t * b + 3 * s * t * t * c + (t**3) * d
    v = (s * s) * (b - a) + 2 * s * t * (c - b) + (t * t) * (d - c)
    return q, v


def contacts(p, t):
    a, v = point(p, t)
    k = round(t)
    if length(a - p[k % len(p), 0]) < 0.47 or abs(k - t) < 0.085:
        return float(k)
    return t


def preserved(p, start, end):
    # Cubic restriction via its two endpoint jets. An incoming tangent
    # at a corner belongs to the previous segment, even at a seam.
    result = []
    i = start
    while end - i > 1e-7:
        j = min(end, np.floor(i) + 1)
        x, u = point(p, i)
        y, v = point(p, j)
        if j == round(j):
            v = y - p[(int(j) - 1) % len(p), 2]
        result.append([x, x + (j - i) * u, y - (j - i) * v])
        i = j
    return np.array(result)


def landmarks(x):
    a = x[1:] - x[:-1]
    u = unit(a)
    v = unit(x[2:] - x[:-2])
    turn = np.zeros(len(x))
    turn[1:-1] = np.arccos(dot(u[:-1], u[1:]).clip(-1, 1))
    broad = np.zeros_like(turn)
    broad[2:-2] = np.arccos(dot(v[:-2], v[2:]).clip(-1, 1))
    score = turn + 0.58 * broad
    selected = {0, len(x) - 1}
    corner = set()
    for i in np.argsort(-score, kind="stable"):
        if score[i] < 1.0:
            break
        if min(abs(i - k) for k in selected) > 2:
            selected.add(int(i))
            corner.add(int(i))
    q = 0.25 + 0.95 * turn.clip(0, 0.76) + 0.2 * broad + np.r_[length(a), 0.0] * 0.095
    work = np.r_[0.0, np.cumsum((q[1:] + q[:-1]) * 0.5)]
    # Split large arc/turn intervals first. Keep the representation
    # editable even for a user-supplied noisy terminal.
    while len(selected) < 10:
        ids = np.array(sorted(selected))
        gaps = np.diff(work[ids])
        gaps[np.diff(ids) < 6] = 0.0
        k = int(np.argmax(gaps))
        if gaps[k] < 4.6:
            break
        j = int(np.argmin(abs(work - 0.5 * (work[ids[k]] + work[ids[k + 1]]))))
        selected.add(min(ids[k + 1] - 3, max(ids[k] + 3, j)))
    return sorted(selected), corner


def fit(p, incoming, outgoing):
    knots, corners = landmarks(p)
    x = p.copy()
    x[1:-1] = 0.19 * (p[:-2] + p[2:]) + 0.62 * p[1:-1]
    for k in corners:
        x[k] = p[k]
    velocity = {0: unit(incoming), len(x) - 1: unit(outgoing)}
    for k in knots[1:-1]:
        velocity[k] = unit(x[k + 2] - x[k - 2])
    out = []
    for i, j in zip(knots[:-1], knots[1:], strict=True):
        a, b = x[i], x[j]
        u = velocity[i] if i not in corners else unit(x[i + min(j - i, 2)] - a)
        v = velocity[j] if j not in corners else unit(b - x[j - min(j - i, 2)])
        chord = b - a
        width = length(chord)
        if width < 0.22 or min(dot(chord, u), dot(chord, v)) < 0.012:
            return None
        y = x[i : j + 1]
        arc = np.r_[0.0, length(np.diff(y, axis=0)).cumsum()]
        t = arc[:, None] / arc[-1]
        s = 1 - t
        residual = y - (a * s**2 * (1.0 + 2 * t) + b * t**2 * (1.0 + 2 * s))
        basis = np.stack([3 * s * s * t * u, -3 * s * t * t * v], axis=2).reshape(-1, 2)
        penalty = 0.067
        alpha = np.linalg.solve(
            basis.T @ basis + penalty * np.eye(2),
            basis.T @ residual.ravel() + penalty * arc[-1] / 3.0,
        )
        h, k = alpha.clip(width * 0.13, width * 0.54)
        out.append([a, a + u * h, b - v * k])
    return np.asarray(out)


def location(p, t, s):
    a = t.params[s.start]
    k = s.start + s.span
    b = t.params[k % len(t.frame)] + (k // len(t.frame)) * len(p)
    u = contacts(p, a)
    v = contacts(p, b)
    return u, v


def fresh(p, t, s, shape, change=1.0):
    left, right = location(p, t, s)
    if not 0.05 < right - left < len(p) - 0.05:
        return None
    a, enter = point(p, left)
    b, leave = point(p, right)
    if left == round(left):
        enter = a - p[(int(left) - 1) % len(p), 2]
    side = b - a
    forward = unit(np.array([-side[1], side[0]]))
    if dot(enter, forward) <= 0.02 or dot(leave, forward) >= -0.02:
        return None
    z = canonical(s)
    y = z + change * (np.array(shape).reshape(-1, 2) - z)
    if not (
        np.isfinite(y).all()
        and abs(y[:, 0]).max() < 1.3
        and -0.12 < y[:, 1].min()
        and 0.67 < y[:, 1].max() < 1.30
    ):
        return None
    y[:, 1] /= y[:, 1].max()
    h = np.max((s.local - 0.5 * (a + b)) @ forward)
    curve = 0.5 * (a + b) + y[:, 0:1] * side + y[:, 1:2] * h * forward
    curve[0] = a
    curve[-1] = b
    result = fit(curve, enter, leave)
    return None if result is None else (left, right, result)


def patch(p, sections):
    if not sections:
        return p
    sections = sorted(sections, key=lambda v: v[0])
    result = []
    for k, (a, b, curve) in enumerate(sections):
        t = sections[(k + 1) % len(sections)][0] + (len(p) if k + 1 == len(sections) else 0)
        if t - b < 1.0e-7:
            return None
        result.append(curve)
        result.append(preserved(p, b, t))
    return np.concatenate(result)
