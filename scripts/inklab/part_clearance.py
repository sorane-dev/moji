"""Recover white where two independently positioned components almost touch.

At twice the evaluation size, solve for the smallest axial shift for which
opposing rows have room for a disk of the requested diameter. We attenuate
the correction away from the inner edges, and refuse unbounded shifts when
a division was likely wrong or the components intentionally interlock.
"""

import numpy as np

from elastic_axes import imprint


def required(a, b, clearance):
    # Black pixels denote closed unit squares, hence adjacent rows (distance
    # of one in center units) still have zero separation at their boundaries.
    right = a.shape[1] - a[:, ::-1].argmax(1)
    left = b.argmax(1)
    right[~a.any(1)] = -10000
    left[~b.any(1)] = 10000
    steps = 1 + int(np.floor(clearance))
    need = 0.0
    for i in range(-steps, steps + 1):
        dy = max(abs(i) - 1.0, 0.0)
        delta = (right[: len(a) - i] - left[i:]) if i >= 0 else (right[-i:] - left[: len(a) + i])
        dx = np.sqrt(max(0.0, clearance**2 - dy * dy))
        need = max(need, float(delta.max() + dx))
    return need


def withdraw(pair, axis, amount, compression):
    moved = []
    for side, loops in enumerate(pair):
        coords = np.concatenate([q[:, axis] for _, q in loops])
        start, end = coords.min(), coords.max()
        scale = max(1.0, end - start)
        part = []
        for c, p in loops:
            s = (p[:, axis] - start) / scale
            q = p.copy()
            q[:, axis] += (
                amount * (0.5 if side else -0.5) * (1.0 - compression * (s if side else 1.0 - s))
            )
            part.append((c, q))
        moved.append(part)
    return moved


def clear(pair, turn, diameter=1.35, compression=0.66):
    # Preserve enclosures and keep the outward shift bounded by 2 pixels.
    total = 0.0
    changed = pair
    for _ in range(2):
        a, b = [imprint(shape, 256) >= 128 for shape in changed]
        if turn:
            a, b = a.T, b.T
        need = 0.5 * required(a, b, 2 * diameter)
        if need > 10.0 or need < 0.06:
            break
        amount = min(need, 4.0 - total)
        total += amount
        changed = withdraw(pair, int(turn), total, compression)
        if total >= 4.0:
            break
    return changed, total
