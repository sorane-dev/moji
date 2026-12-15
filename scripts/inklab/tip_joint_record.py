"""Ordered corner observations on a reader-approved practice sample."""

import numpy as np
from tip_priors import ANGLE


def describe(knots, lines):
    """Position, point, two unit tangents and signed exterior angle.

    Straightness refers to the part immediately following a junction. The
    same vote is taken at the start, so all N+1 spans are represented.
    """
    a = [row for row in knots if abs(row[-1]) >= ANGLE]
    seq = [0.0] + [row[0] for row in a] + [96.0]
    types = []
    for u, v in zip(seq, seq[1:]):
        times = np.arange(96) + 0.5
        ok = (times >= u) & (times < v)
        types.append(float(lines[ok].mean()) if ok.any() else 0.0)
    return {"turns": np.asarray(a, dtype=np.float32).round(6).tolist(), "lines": types}


def record(row):
    """Keep one-to-one correspondence, including unsupported signatures."""
    n = len(row["turns"])
    if n > 6:
        return [0.0, 0.0]
    return [float(n), *(v for p in row["turns"] for v in p), *row["lines"]]
