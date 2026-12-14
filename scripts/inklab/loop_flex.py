"""Re-space the strokes of a rare role without rotating straight edges.

When there are very few examples, a program has no learned axes of its
own. Search for ordered images of strips across and along the body.
Compare the remaining ink after laying down the other components. Positions
are free, the order is fixed, and strokes cost more to stretch than gaps.
This does not assign semantic stroke labels.
"""

from functools import lru_cache

import cv2
import numpy as np

from elastic_axes import coupled, imprint


def blur(m, s):
    return cv2.GaussianBlur(m, (0, 0), s)


@lru_cache(maxsize=16)
def states(steps, reach, travel):
    shifts = np.arange(-reach, reach + 1)
    jump = np.arange(-travel, travel + 1)
    idx = np.arange(len(shifts))[:, None] - jump
    border = (idx < 0) | (idx >= len(shifts))
    idx = idx.clip(0, len(shifts) - 1)
    add = np.arange(128)[:, None] + shifts + 1
    add[(add < 0) | (add > 128)] = 0
    return idx, shifts, border, add, jump


def match(mask, other, field, axis, reach=30, step=4, sigma=1.5, rigidity=1.0, travel=2):
    """Cost of assigning each row to every row in a search band."""

    def prepare(v, s):
        b = blur(v, s)
        return b if axis == 1 else b.T

    remain = field * (1.0 - other)
    cost = np.zeros((128, 128), np.float32)
    for s, w in ((sigma, 0.76), (0.64, 0.24)):
        a = prepare(mask, s)
        b = prepare(remain, s)
        # Cross term includes a premium on collisions with the other part.
        cost += w * ((b * b).sum(1)[None, :] - 2.0 * (a @ (b - 0.19 * prepare(other, s)).T))
    d = mask.mean(axis=axis)
    mass = (mask.sum(axis=axis) + 1.0)[:, None]
    idx, shifts, border, add, jump = states(step, reach, travel)
    pad = np.pad(cost, ((0, 0), (1, 0)), constant_values=0)
    score = pad[np.arange(128)[:, None], add]
    # Avoid moving onto a background patch when the generator is uncertain.
    score += mass * (shifts[None, :] ** 2) * (0.000146 * rigidity)
    score += mass * (add == 0) * 1.2
    reduce = score.reshape(128 // step, step, -1).sum(1)
    d = d.reshape(-1, step).mean(1)
    # Penalize compression inside a stem more than expansion of a counter.
    slope = (jump / step) ** 2
    penalty = 22.0 + (125.0 * np.minimum(d[1:], d[:-1]).clip(0.0, 0.8))
    edge = border * 1.0e6
    previous = reduce[0]
    back = []
    col = np.arange(len(shifts))
    for row, weight in zip(reduce[1:], penalty, strict=True):
        values = previous[idx] + edge + weight * slope
        which = np.argmin(values, axis=1)
        back.append(idx[col, which])
        previous = row + values[col, which]
    j = int(previous.argmin())
    trace = [j]
    for table in back[::-1]:
        j = table[j]
        trace.append(j)
    displacement = shifts[trace[::-1]].astype(np.float64)
    # Smooth the velocity jumps around the narrow pen terminals.
    smooth = np.convolve(
        np.pad(displacement, (2, 2), mode="edge"), [0.08, 0.24, 0.36, 0.24, 0.08], "valid"
    )
    return smooth


def bend(paths, axis, offset):
    grid = (np.arange(len(offset)) + 0.5) * (128.0 / len(offset))
    result = []
    for ops, p in paths:
        points = p.copy()
        a = points[:, axis]
        a += np.interp(a, grid, offset)
        result.append((ops, points))
    return result


def mask_of(paths):
    return imprint(paths).astype(np.float32) / 255.0


def residual(maps, j):
    others = [a for k, a in enumerate(maps) if k != j]
    return np.maximum.reduce(others) if others else np.zeros_like(maps[0])


def loss(field, m, other):
    miss = m * (1.0 - other) + other - field
    return float(
        np.square(miss).sum() * 0.48
        + np.square(blur(miss, 1.65)).sum() * 1.12
        + (m * other).sum() * 0.59
    )


def space(layer, field, roles, op, stages=(1.65, 1.12), minimum=0):
    forms = list(layer)
    maps = [mask_of(s) for s in layer]
    order = sorted(range(len(roles)), key=lambda j: -roles[j].pattern.count)
    directions = (0, 1) if op in "⿰⿲" else (1, 0)
    for sigma in stages:
        for j in order:
            count = roles[j].pattern.count
            if minimum and count > minimum:
                continue
            other = residual(maps, j)
            rigid = 1.0 + 1.55 * np.log(count)
            for axis in directions:
                x = maps[j]
                offsets = match(x, other, field, axis, sigma=sigma, rigidity=rigid)
                if np.max(abs(offsets)) < 0.1:
                    continue
                updated = bend(forms[j], axis, offsets)
                new = mask_of(updated)
                if loss(field, new, other) < loss(field, x, other):
                    forms[j], maps[j] = updated, new
    return forms


def fit(g, method="ordered"):
    field = g.guide.astype(np.float32) / 255.0
    if method in ("ordered", "seated", "rare"):
        x = space(
            g.design("registered"),
            field,
            g.winners,
            g.keys[0][0],
            minimum=3 if method == "rare" else 0,
        )
        if method == "ordered":
            return x
        return [coupled(part, g.surface)[0] for part in x]
    return g.design(method)
