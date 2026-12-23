"""Check whether a topology change repairs the guide or breaks a different part.

Whole-glyph counts can hide a closed counter paired with a spurious one. Keep
all successful reference matches. An unmatched newly produced island or hole
must have a unique previously unmatched counterpart in the same place.
"""

import numpy as np
from metrics import components
from quality import holes


def matches(a, b):
    n, m = int(a.max()), int(b.max())
    cross = np.bincount((a * (m + 1) + b).ravel(), minlength=(n + 1) * (m + 1)).reshape(
        n + 1, m + 1
    )
    area = cross[1:, 1:]
    supported = (2 * area > cross[1:].sum(axis=1, keepdims=True)) & (
        2 * area > cross[:, 1:].sum(axis=0, keepdims=True)
    )
    return supported, area.any(1)


def regions(ref, before, after):
    if ref.shape != before.shape or before.shape != after.shape or ref.ndim != 2:
        raise ValueError("incompatible regions")
    a, covered_a = matches(ref, before)
    b, covered_b = matches(ref, after)
    # A guide feature must not disappear or lose a reliable correspondence.
    if np.any(covered_a & ~covered_b) or np.any(a.any(1) & ~b.any(1)):
        return False, False
    free_a = ~a.any(0)
    free_b = ~b.any(0)
    if free_b.any():
        inherited = matches(before, after)[0][free_a][:, free_b]
        if not inherited.any(0).all():
            return False, False
    improved = bool(
        b.sum() > a.sum()
        or covered_b.sum() > covered_a.sum()
        or free_b.sum() < free_a.sum()
    )
    return True, improved


def support(reference, before, after):
    ink = [components(q)[0] for q in (reference, before, after)]
    openings = [holes(q) for q in (reference, before, after)]
    a, b = regions(*ink)
    c, d = regions(*openings)
    return a and c, (b or d) and a and c
