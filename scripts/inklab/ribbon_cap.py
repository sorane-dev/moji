"""Separate a perpendicular cut of the pen from the orientation of its axis."""

import numpy as np
from ribbon_cast import plain
from ribbon_shape import X


def caps(ink, level, span, cx, h):
    # At each fully covered row, measure an exposed ink end from outside
    # the letter by integrating fractional coverage. A square cut has a
    # nearly constant overhang across those rows. A rounded end recedes
    # near the upper and lower edges. Count only uninterrupted windows.
    line = np.flatnonzero(abs(X - level) < h * 0.47)
    if len(line) < 4 or span < 4 * h:
        return []
    out = []
    for side in (-1, 1):
        end = cx + side * span * 0.5
        along = (X - end) * side
        take = np.flatnonzero(abs(along) < 0.76 * h + 1.5)[::side]
        if len(take) < 6:
            continue
        y = ink[np.ix_(line, take)].astype(float) / 255
        widths = y.sum(1)
        if (y[:, 0] < 0.7).any() or (y[:, -1] > 0.2).any():
            continue
        if (np.diff(y, axis=1) > 0.08).any():
            continue
        # Normalize by nominal thickness so optical sizes can differ.
        out.append(float(np.std(widths) / h))
    return out


def measure(tab, letters, ids, values, plate):
    if len(plate) != len(letters):
        raise ValueError("reference order")
    scores = []
    for j in np.flatnonzero(plain(values)):
        r = tab[ids[j]]
        y, x, w, h = values[j, 3:7]
        img = plate[letters.index(r.c)]
        scores.extend(caps(img.T if r.axis else img, y, w, x, np.exp(h)))
    return np.array(scores)


def squares(tab, letters, ids, values, plate):
    q = measure(tab, letters, ids, values, plate)
    return 0.0 if not len(q) else float((q < 0.023).sum() / (len(q) + 1))
