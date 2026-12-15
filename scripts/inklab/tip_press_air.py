"""Prefer the learned draft while leaving room for the original intervals.

A bounded projection on the per-stroke interpolation factors and shifts.
Account for simultaneous changes to both sides of a gap. Re-render the
actual curves at each level. Check the result independently after drawing.
"""

import numpy as np
import shapely

from tip_stocks import shape
from tip_press_draw import warp


def signed(a, b):
    """For the *proposal only*, use a hydraulic diameter inside overlaps."""
    d = -shapely.distance(a, b)
    i = d == 0
    if i.any():
        p = shapely.intersection(a[i], b[i])
        area = shapely.area(p)
        d[i] = np.where(area > 0.25, 4 * area / np.maximum(1e-3, shapely.length(p)), 0)
    return d


def pair_indices(src, dst):
    box = shapely.bounds(src)
    after = shapely.bounds(dst)
    xy = np.minimum(box[:, :2], after[:, :2])
    wh = np.maximum(box[:, 2:], after[:, 2:])
    return np.nonzero(
        np.triu(((xy[:, None] - wh[None, :] < 102) & (xy[None, :] - wh[:, None] < 102)).all(2), 1)
    )


def project(a, b, scatter, costs, rounds=80):
    # Minimize sum(cost * (x - x0)^2) under A x <= b.
    # Sequential dual coordinate descent also handles redundant intervals.
    q = 1.0 / np.sqrt(costs)
    mat = a * q
    norm = np.linalg.norm(mat, axis=1).clip(1e-5)
    val = (b - a @ scatter) / norm
    mat /= norm[:, None]
    z = np.zeros_like(scatter)
    dual = np.zeros(len(mat))
    for _ in range(rounds):
        largest = 0.0
        for j, v in enumerate(mat):
            step = max(-dual[j], v @ z - val[j])
            if abs(step) < 1e-5:
                continue
            z -= v * step
            dual[j] += step
            largest = max(largest, abs(step))
        if largest < 1.0e-4:
            break
    return scatter + q * z


def propose(src, dst, limit=18.0, move=24, cohesion=0.10):
    n = len(src)
    i, j = pair_indices(src, dst)
    old = signed(src[i], src[j])
    goal = signed(dst[i], dst[j])
    a = signed(src[i], dst[j])
    b = signed(dst[i], src[j])
    margin = np.where(old > 0, np.minimum(old * 0.6, 6), np.maximum(old * 0.48, -limit))
    need = np.where(old > 0, -1.0, 1.0)
    risky = (need * (np.stack([old, goal, a, b]) - margin)).max(0) > -2 * move
    i, j, old, goal, a, b, need, margin = [s[risky] for s in (i, j, old, goal, a, b, need, margin)]
    # At a slit the derivative of separation is the projected relative
    # shift. Use the non-overlapping member of the two configurations.
    direction = np.zeros((len(i), 2))
    for selector, contours in [(old < 0, src), ((old >= 0) & (goal < 0), dst)]:
        if not selector.any():
            continue
        part = shapely.shortest_line(contours[i[selector]], contours[j[selector]])
        pts = shapely.get_coordinates(part).reshape(-1, 2, 2)
        u = pts[:, 1] - pts[:, 0]
        direction[selector] = u / np.linalg.norm(u, axis=1, keepdims=True).clip(0.01)
    base = np.zeros((len(i), n, 3))
    idx = np.arange(len(i))
    base[idx, i, 0] = (goal - a + b - old) / 2
    base[idx, j, 0] = (goal - b + a - old) / 2
    base[idx, i, 1:] = direction
    base[idx, j, 1:] = -direction
    pin = np.tile([1.0, 0.0, 0.0], n)
    pref = np.tile([1.0, 1.0 / max(0.1, move) ** 2, 1.0 / max(0.1, move) ** 2], n)
    mat = np.vstack([base.reshape(len(i), n * 3) * need[:, None], np.eye(n * 3), -np.eye(n * 3)])
    con = np.r_[(margin - old) * need, np.tile([1, move, move], n), np.tile([0, move, move], n)]
    x = project(mat, con, pin, pref).reshape(n, 3)
    x[:, 0] = x[:, 0].clip(0, 1)
    x[:, 1:] = x[:, 1:].clip(-move, move)
    x[:, 0] *= 1 - cohesion * (1 - x[:, 0].mean())
    return x


def adjust(svg, xy):
    return warp(svg, *(np.asarray(xy) / 1000), 0, 0, (0, 0))


def draw(stocks, limit=18.0, move=24, guard=True):
    """List of drafts, from the original to the full learned proposal."""
    book = {}

    def get(i, step, shift):
        key = (i, step, *shift)
        if key not in book:
            path = adjust(stocks[step][i], shift)
            book[key] = (path, shape(path))
        return book[key]

    n = len(stocks[0])
    size = len(stocks) - 1
    src, dst = [np.array([get(i, step, (0.0, 0.0))[1] for i in range(n)]) for step in (0, size)]
    chosen = propose(src, dst, limit, move)
    start = np.rint(chosen[:, 0] * size).astype(int)
    retention = start.copy()
    i, j = pair_indices(src, dst)
    old = signed(src[i], src[j])
    count = 0
    active = np.maximum(1, start)
    amount = active.copy()
    while True:
        shifts = chosen[:, 1:] * (amount / active)[:, None]
        paths, curves = zip(*(get(k, retention[k], shifts[k]) for k in range(n)))
        slots = np.array(curves)
        after = signed(slots[i], slots[j])
        changes = (after > 0) != (old > 0)
        bad = changes | ((old < 0) & (after > np.maximum(-5, old * 0.25) + 0.03))
        if not bad.any() or not guard:
            break
        edges = [j[bad], i[bad]]
        involved = np.unique(np.r_[tuple(edges)])
        assert amount[involved].max() > 0
        amount[involved] = np.maximum(amount[involved] - 1, 0)
        retention = np.minimum(amount, start)
        count += 1
    return paths, dict(
        retention=retention.tolist(),
        initial=start.tolist(),
        steps=size,
        iterations=count,
        moved=np.round(shifts, 2).tolist(),
        transitions=int(changes.sum()),
    )
