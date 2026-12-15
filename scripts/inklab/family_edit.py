"""Apply sparse human hints across an unrelated set of cubic outlines.

All controls of a glyph respond to the same latent coefficients. A hint
constrains either one coordinate of one point or the gap between two points.
The latent norm is the precision of the reference fit, divided by the
explicit Gaussian regularizer. A prior-only session has identity precision.
"""

from dataclasses import dataclass

import numpy as np
from scipy.sparse.linalg import spsolve

from cut_geometry import prepare
from cut_motion import outline_info, positive_links
from cut_space import smooth_energy
from family_port import Design

RATE = 0.128  # 1/1000 em to 128-pixel units
LEVELS = 4096
RIDGE = 0.16
TERMS = 6
SCOPES = ("all", "basic", "detail")


def fit_change(precision, observation, desired, scope="all", strength=RIDGE):
    """Ridge fit. Detail changes are orthogonal to global actions under G."""
    g = np.asarray(precision, dtype=float)
    v = np.asarray(observation, dtype=float).reshape(-1, len(g))
    y = np.asarray(desired, dtype=float)
    if v.shape[0] != len(y) or strength <= 0 or scope not in SCOPES:
        raise ValueError("invalid hint dimensions, prior or scope")
    if len(y) == 0:
        return np.zeros(len(g))
    if scope == "basic":
        v = v[:, :TERMS]
        g = g[:TERMS, :TERMS]
    elif scope == "detail":
        # span of [-G00^-1 G01; I]. No unconstrained movement along
        # thickening, shift or scale, even when neural modes contain them.
        q = np.vstack(
            [-np.linalg.solve(g[:TERMS, :TERMS], g[:TERMS, TERMS:]), np.eye(len(g) - TERMS)]
        )
        v = v @ q
        g = q.T @ g @ q
    result = np.linalg.solve(v.T @ v + strength * g, v.T @ y)
    if scope == "basic":
        result = np.pad(result, (0, len(precision) - TERMS))
    if scope == "detail":
        result = q @ result
    if not np.isfinite(result).all():
        raise ValueError("invalid hint value")
    return result


def quantize(z):
    vals = np.rint(z * LEVELS)
    if not np.isfinite(vals).all() or np.abs(vals).max() > 32767:
        raise ValueError("design field cannot be packed")
    return vals.astype("<i2")


@dataclass
class Letter:
    x: np.ndarray
    on: np.ndarray
    ends: np.ndarray
    next: np.ndarray
    response: np.ndarray

    @classmethod
    def create(cls, item, modes):
        # Tangent regularization is linear. Apply it once to all modes.
        x = np.rint(item["x"].astype(float) / RATE).astype(int)
        ends = outline_info(item)[1] + 1
        step = modes.transpose(0, 2, 1).reshape(x.size, -1)
        smooth = spsolve(smooth_energy(item).tocsc(), step.astype(float))
        return cls(x, item["on"], ends, item["adj"][:, 1], quantize(smooth))

    @classmethod
    def from_paths(cls, net, paths):
        item = prepare(paths)
        return cls.create(item, net.modes(item))

    def draw(self, coeff):
        effect = (self.response @ coeff).reshape(-1, 2) / (RATE * LEVELS)
        raw = positive_links(self.x, self.next, effect, strength=0.0)
        return np.rint(self.x + raw).astype(int)

    def row(self, p, axis, other=None):
        if axis not in [0, 1] or not 0 <= p < len(self.x):
            raise IndexError("invalid axis or control index")
        obs = self.response[2 * p + axis].astype(float)
        if other is not None:
            if not 0 <= other < len(self.x) or p == other:
                raise IndexError("invalid pair of controls")
            obs -= self.response[2 * other + axis]
        return obs / LEVELS

    def handles(self, axis):
        # Find the points on straight sides crossing the body centre
        # at fixed x or y. For 口 exactly four edges occur on each axis.
        k = self.next
        x, y = self.x[:, [axis, 1 - axis]].T
        mask = self.on & self.on[k] & (x == x[k]) & ((y <= 500) != (y[k] <= 500))
        centers = np.flatnonzero(mask)
        return centers[np.argsort(x[centers])].tolist()


def blank(net):
    n = TERMS + net.setup["width"]
    return Design(np.zeros(n), np.eye(n) * net.fit["ridge"])


def adjust(design, ridge, letters, hints, scope="all", strength=RIDGE):
    scores, desired = [], []
    for c, index, axis, amount, other in hints:
        if not isinstance(amount, (int, float)) or not abs(amount) <= 200:
            raise ValueError("choose a movement up to 200 units")
        scores.append(letters[c].row(index, axis, other))
        desired.append(amount * RATE)
    delta = fit_change(design.gram / ridge, scores, desired, scope, strength)
    # The edit acts on the displacement, never on the reference itself.
    return design.coefficients + delta
