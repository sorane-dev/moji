"""Render a beam of learned one-stroke programs and fit to predicted ink.

Only a damaged program and the two predictions reach the inner search.
The unmodified program is never a candidate when recovering a deleted stroke.
"""

from itertools import batched

import numpy as np
from pen_data import KINDS, POINTS, parse
from pen_oracle import render

COUNT = 7
STEPS = (2.4, 1.4, 0.65, 0.35)
SHEET = 384
MIN_MASS = 3 * 255


def serialize(tag, points):
    """Convert the joint class and four predicted knots to a KAGE entry."""
    kind, head, tail, orientation = tag
    x = np.asarray(points, np.float32)
    if x.shape != (4, 2) or not np.isfinite(x).all():
        raise ValueError("invalid knots")
    n = POINTS[KINDS.index(int(kind) % 100)]
    if n == 2:
        x = x[[0, 3]]
        if orientation:
            x[:, 2 - orientation] = x[:, 2 - orientation].mean()
    elif n == 3:
        x = np.stack([x[0], (x[1] + x[2]) * 0.5, x[-1]])
    x = np.round(x.clip(0, 200), 1)
    if np.min(np.linalg.norm(np.diff(x, axis=0), axis=1)) < 0.5:
        return None
    raw = [str(int(q)) for q in (kind, head, tail)]
    return ":".join(raw + [f"{v:.1f}".rstrip("0").rstrip(".") for v in x.ravel()])


def quality(x, goal, rendered):
    """Estimate the fraction of predicted missing ink explained by the stroke.

    Neighbouring density changes produce signed residuals. Do not use true
    restored pixels or the order of the deleted stroke to choose a candidate.
    """
    if (
        x.shape != goal.shape
        or x.shape != rendered.shape
        or x.ndim != 3
        or any(a.dtype != np.uint8 for a in (x, goal, rendered))
        or np.any(goal < x)
    ):
        raise ValueError("invalid render comparison")
    delta = rendered.astype(np.int16) - x
    added = np.maximum(delta, 0)
    proposal = goal - x
    common = np.minimum(added, proposal)
    a = added.sum((1, 2))
    b = proposal.sum((1, 2))
    score = (2 * common.sum((1, 2)) - a) / np.maximum(b, 1)
    # Ignore small global fluctuations, discourage destructive local edits.
    loss = np.maximum(-delta - 48, 0).sum((1, 2))
    return np.where(b >= MIN_MASS, score - 0.35 * loss / np.maximum(b, 1), -10.0)


def beam(labels, p, y):
    if len(labels) + 1 != len(p) or not np.isfinite(p).all():
        raise ValueError("bad pen head")
    return [serialize(labels[k], y) for k in np.argsort(-p[:-1], kind="stable")[:COUNT]]


def variants(pen, step):
    if pen is None:
        return []
    tag, x = parse(pen)
    direction = x[-1] - x[0]
    length = max(float(np.linalg.norm(direction)), 1.0)
    t = np.array([0, 1 / 3, 2 / 3, 1], np.float32)[:, None]
    result = []
    for sign in (-1, 1):
        d = sign * step
        for axis in np.eye(2, dtype=np.float32):
            result.append(serialize(tag, x + axis * d))
            for weights in (t, 1 - t):
                result.append(serialize(tag, x + d * axis * weights))
        result.append(serialize(tag, x + d * (2 * t - 1) * direction / length))
        if tag[0] % 100 != 1:
            for axis in np.eye(2, dtype=np.float32):
                v = x.copy()
                v[1:3] += axis * d
                result.append(serialize(tag, v))
    return result


def search(source, deps, candidate, target, labels, prob, points, *, steps=STEPS):
    n = len(source)
    if (
        n == 0
        or len(candidate) != n
        or len(target) != n
        or prob.shape != (n, len(labels) + 1)
        or points.shape != (n, 4, 2)
    ):
        raise ValueError("unaligned recovery requests")
    mass = (target.astype(int) - candidate).sum((1, 2))
    active = mass >= MIN_MASS
    seen = [set() for _ in range(n)]
    chosen = [None] * n
    score = np.full(n, -20.0)
    history = []
    for turn, step in enumerate((None, *steps)):

        def generate(active=active, step=step):
            for i in np.flatnonzero(active):
                options = (
                    beam(labels, prob[i], points[i])
                    if step is None
                    else variants(chosen[i], step)
                )
                for pen in options:
                    if pen is not None and pen not in seen[i]:
                        seen[i].add(pen)
                        yield i, pen

        for group in batched(generate(), SHEET):
            idx = np.asarray([i for i, p in group])
            programs = [source[i] + "$" + p for i, p in group]
            out, outside = render(programs, deps, sizes=(128,))
            values = quality(candidate[idx], target[idx], out[128])
            for (i, entry), value, clipped in zip(
                group, values, outside[128], strict=True
            ):
                if not clipped and value > score[i]:
                    chosen[i] = entry
                    score[i] = value
        history.append((chosen.copy(), score.copy()))
        # Unexplained strokes can be shifted in the first two iterations;
        # stop spending compute on proposals far outside the predicted area.
        if turn == 2:
            active &= score > -0.85
    return history, np.asarray([len(s) for s in seen])
