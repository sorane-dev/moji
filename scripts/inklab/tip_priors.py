"""Local statistics of the discontinuities present in the demonstrations."""

import json
import numpy as np
from scipy.ndimage import gaussian_filter1d
from sources import hash_of

ANGLE = 0.4
SAMPLES = 97


def dense(idx, joint, line):
    """Heat, sub-sample position, corner, two tangents, straight, angle."""
    size = len(line)
    y = np.zeros((size, SAMPLES, 10), np.float32)
    y[:, :-1, 8] = line
    y[:, -1, 8] = line[:, -1]
    mask = abs(joint[:, -1]) >= ANGLE
    row = np.repeat(np.arange(size), np.diff(idx))[mask]
    q = joint[mask]
    t = q[:, 0]
    at = t.round().astype(np.int32)
    # Nearest active knot wins if two have support in common.
    for r in (2, -2, 1, -1, 0):
        i = at + r
        offset = t - i
        ok = (i > 0) & (i < SAMPLES - 1) & (abs(offset) < 1.65)
        near = np.flatnonzero(ok)
        prev = y[row[near], i[near], 0]
        strength = np.minimum(1.0, (1.65 - abs(offset[near])) / 1.12)
        near = near[strength > prev]
        a, b = row[near], i[near]
        y[a, b, 0] = np.minimum(1.0, (1.65 - abs(offset[near])) / 1.12)
        y[a, b, 1] = offset[near]
        y[a, b, 2:8] = q[near, 1:7]
        y[a, b, 9] = q[near, 7]
    return y


def edge_set(root, face):
    file = root / "nibs/edges" / (face + ".npz")
    record = json.loads(file.with_suffix(".json").read_text())
    if hash_of(file) != record["sha"]:
        raise ValueError("edge labels changed")
    with np.load(file) as z:
        return dense(z["idx"], z["joint"], z["straight"])


def signature(kind, values):
    """Signed corner density / line fraction / expected count."""
    samples = []
    for k in range(4):
        rows = values[kind == k]
        if not len(rows):
            raise ValueError("no reference of a required type")
        active = (abs(rows[:, :, 1]) <= 0.5) & (rows[:, :, 0] > 0)
        turn = rows[:, :, 9]
        sign = np.stack([active & (turn > 0), active & (turn < 0)], -1).mean(0)
        hist = gaussian_filter1d(sign, 3.0, axis=0, mode="constant") * 8.0
        line = gaussian_filter1d(rows[:, :, 8].mean(0), 2.0, axis=0)
        n = np.ones(SAMPLES) * active.sum(1).mean() * 0.5
        samples.append(np.column_stack([hist, line, n]))
    return np.stack(samples).astype(np.float32)
