"""A stroke has an axis, a width profile and evidence of crossings.

Coordinates are given in the original em units (128). For verticals,
interchange the axes, so that x always runs along the stroke. Keep the
measurement of public edges independent of the hidden-section predictor.
"""

from dataclasses import dataclass

import numpy as np

COUNT = 33
TIME = np.linspace(0.035, 0.965, COUNT)
X = np.arange(128) + 0.5
NAMES = "axis start span score fit body occluded support tilt bend asym level thickness slope bulge taper ink_before ink_after".split()
T = (TIME - 0.5) * 2
BASIS = np.stack([np.ones_like(T), T, T**2 - 1 / 3, T**3 - 3 * T / 5], axis=1)


def low_order(y, w):
    return np.linalg.solve(
        BASIS.T @ (BASIS * w[:, None]) + np.diag([0, 0, 0.04, 0.1]), (w * y) @ BASIS
    )


def public_edges(a, mu, width):
    # a is indexed at x, then y. Find the connected dark run nearest the
    # predicted centre, never an unrelated stroke in a neighbouring row.
    # Use area including partially covered pixels at both edges.
    row = np.arange(len(a))
    j = np.floor(mu).astype(int).clip(0, 127)
    ix = np.arange(128)
    dark = a > 0.39
    above = np.maximum.accumulate(np.where(~dark, ix, -1), axis=1)[row, j]
    below = np.minimum.accumulate(np.where(~dark, ix, 128)[:, ::-1], axis=1)[:, ::-1][row, j]
    use = (above < j) & (below > j)
    support = (ix >= above[:, None]) & (ix <= below[:, None])
    mass = (a * support).sum(1)
    mid = ((a * support) @ X) / mass.clip(0.02)
    ok = use & (abs(mass - width) < (1.65 + 0.31 * width)) & (abs(mid - mu) < (1.25 + 0.2 * width))
    return np.where(ok, mid, mu), np.where(ok, mass, width), ok


@dataclass
class Shape:
    axis: int
    start: float
    span: float
    score: float
    fit: float
    body: float
    mid: np.ndarray
    thick: np.ndarray
    crossed: np.ndarray
    public: np.ndarray

    @property
    def pos(self):
        return self.start + TIME * self.span

    def stats(self):
        w = 0.35 + 0.65 * self.public
        # Separate the average thickness from its gradient and the
        # end-to-middle contrast. For the centreline, slope is independent
        # of the absolute width of the character.
        level, lean, bend, asym = low_order(self.mid, w)
        height, slope, bulge, taper = low_order(self.thick, w)
        return np.r_[
            self.axis,
            self.start,
            self.span,
            self.score,
            self.fit,
            self.body,
            self.crossed.mean(),
            self.public.mean(),
            2.0 * lean / self.span,
            -bend / self.span,
            asym / self.span,
            level,
            height,
            slope,
            bulge,
            taper,
            self.thick[:4].mean(),
            self.thick[-4:].mean(),
        ]

    def features(self):
        return np.r_[self.stats(), self.mid, self.thick, self.crossed, self.public]

    @classmethod
    def restore(cls, row):
        return cls(int(row[0]), *row[1:6], *row[len(NAMES) :].reshape(4, COUNT))


def profile(tr, a, part, rest):
    fit = tr.align()
    alpha = fit.warp(part)
    cover = fit.warp(rest)
    raw = a.astype(np.float32) / 255 if a.dtype == np.uint8 else a
    if not tr.axis:
        alpha, cover, raw = alpha.T, cover.T, raw.T
    mass = alpha.sum(1)
    if mass.sum() < 20.0:
        return None
    limit = max(0.75, 0.28 * np.quantile(mass[mass > 0.12], 0.65))
    valid = np.flatnonzero(mass > limit)
    if not len(valid):
        return None
    pieces = np.split(valid, 1 + np.flatnonzero(np.diff(valid) > 3))
    use = max(pieces, key=len)
    if len(use) < 16:
        return None
    left, right = int(use[0]), int(use[-1])
    width = float(right - left + 1)
    if width < 0.56 * tr.length or width > tr.length * 1.45:
        return None
    span = left + TIME * width
    # Excess probability away from printed ink and sharp jumps between
    # two lobes are signs of a rejected prompt, not stroke information.
    matched = (alpha * raw).sum() / mass.sum()
    strength = float(mass[use].mean())
    if matched < 0.64 or strength > width * 0.65 or strength < 0.85:
        return None
    mu = (alpha @ X) / mass.clip(0.1)
    both = (alpha * cover).sum(1) / mass.clip(0.1)
    y, h, good = public_edges(raw, mu, mass)
    use = use[mass[use] > 0.1]

    def trace(t):
        return np.interp(span, X[use], t[use])

    center = trace(y)
    thick = trace(h)
    if np.abs(np.diff(center)).max() > max(4.5, 0.105 * width):
        return None
    return Shape(
        tr.axis,
        float(left),
        width,
        tr.score,
        matched,
        tr.length,
        center,
        thick,
        trace(both),
        trace(good),
    )
