"""Measures of pen movement expressed at the scale of the em, not glyph ID.

The responses encode size/placement, orientation, curvature and pen
pressure independently. See also `reconstruct` for the two visible edges
of a mark up to this level of detail.
"""

import numpy as np

from kana_data import PANEL, REF, positions
from kana_rules import script, weights
from panel_context import PLATES
from ribbon_families import registry
from ribbon_shape import BASIS
from term_data import VALID, TRAIN

TRAITS = "tilt bend twist level along span ink slope swell ends".split()
D = len(TRAITS)
# Native units per typical design change. Keep the scale choices fixed.
FLOOR = np.array([0.035, 0.028, 0.025, 2.0, 2.5, 4.0, 0.14, 0.10, 0.12, 0.16])
TYPICAL = np.array([0.16, 0.12, 0.09, 32, 32, 32, 0.50, 0.32, 0.44, 0.45])
DEFAULT = np.array([0.0, 0.0, 0.0, 64.0, 64.0, 65.0, np.log(8.0), 0.0, 0.0, 0.0])
OFF = DEFAULT / TYPICAL
DEVREF = "".join(c for c in PLATES["kana"] if c in TRAIN)
POOL = REF + TRAIN


def interpret(a):
    """One row per mark, with slopes and pressure relative to size."""
    h = a[..., 12].clip(0.3)
    return np.concatenate(
        [
            a[..., 8:12],
            (a[..., 1:2] + a[..., 2:3] * 0.5),
            a[..., 2:3],
            np.log(h[..., None]),
            a[..., 13:16] / h[..., None],
        ],
        -1,
    )


def reconstruct(y, basis=BASIS):
    """Two smooth edges of a predicted stroke in reading coordinates."""
    span = y[..., 5:6].clip(10, 135)
    b = np.stack(
        [
            y[..., 3],
            0.5 * y[..., 0] * span[..., 0],
            -y[..., 1] * span[..., 0],
            y[..., 2] * span[..., 0],
        ],
        -1,
    )
    v = np.exp(y[..., 6:7]) * (1 + y[..., 7:10] @ basis[:, 1:].T)
    mu = b @ basis.T
    along = y[..., 4:5] + 0.5 * basis[:, 1] * span
    return along, mu, v.clip(0.5, 40.0)


class Marks:
    def __init__(self, root, model):
        self.model = model
        self.table, self.seen, self.raw = registry(root, model)
        self.values = interpret(self.raw)
        self.axis = np.array([t.axis for t in self.table])
        self.letter = np.array([t.c for t in self.table])
        self.scripts = np.array([script(c) for c in self.letter])
        self.centre = np.stack([t.location for t in self.table])
        self.train = positions("train")
        self.unique = np.flatnonzero(self.group(TRAIN + REF))
        self.control = np.flatnonzero(self.group(VALID))
        self.w = weights(PANEL["train"])
        self.n = self.seen[self.train].sum(0)
        self.quality = (0.6 * self.raw[..., 7] + 0.4 * self.raw[..., 4]) * self.seen
        self.stable = (self.centre[:, 2] >= 43) & (self.n >= 32)

    def group(self, letters):
        return np.isin(self.letter, list(letters))

    def refs(self, i, letters):
        return np.flatnonzero(self.group(letters) & self.seen[i])

    def plain(self, idx=None):
        mask = self.seen[self.train]
        if idx is not None:
            mask = mask & np.isin(self.train, idx)[:, None]
        w = (np.sqrt(self.w)[:, None] * mask)[..., None]
        w = w / w.sum(0).clip(1e-5)
        values = self.values[self.train]

        # Center and scale using only entries visible in training.
        def stats(x):
            mean = (w * x).sum(0)
            sd = np.sqrt(((x - mean) ** 2 * w).sum(0))
            return mean, np.maximum(sd, FLOOR)

        first, scale = stats(values)
        limited = np.clip(values, first - 2.5 * scale, first + 2.5 * scale)
        m, s = stats(limited)
        z = np.clip((self.values - m) / s, -3.2, 3.2) * self.seen[:, :, None]
        return m, s, z
