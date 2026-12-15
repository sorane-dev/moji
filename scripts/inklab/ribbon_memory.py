"""Design covariances across letters. One column is a mark, never a pixel.

A pair of marks need not both be observed in every face. Compute statistics
on their actual intersection. Withholding a family recomputes centring,
normalisation and all of these statistics from the remaining examples.
"""

from dataclasses import dataclass

import numpy as np

from kana_data import PANEL
from kana_rules import groups
from ribbon_traits import D, DEFAULT, TYPICAL, FLOOR


def tr(x):
    return x.transpose(0, 2, 1) if x.ndim == 3 else x.T


@dataclass
class Memory:
    ids: np.ndarray
    hold: np.ndarray
    mean: np.ndarray
    sd: np.ndarray
    examples: np.ndarray
    props: np.ndarray

    def lookup(self, q, h, k):
        cols = np.full(self.mean.shape[0], -1)
        cols[self.ids] = np.arange(len(self.ids))
        if (cols[q] < 0).any() or (cols[k] < 0).any():
            raise ValueError("mark out of scope")
        return self.props[cols[q, None] if q.ndim == 0 else cols[q][:, None], h[:, None], cols[k]]


def remember(m, ids=None, hold=None):
    if ids is None:
        ids = np.arange(len(m.table))
    if hold is None:
        hold = np.empty(0, int)
    use = np.setdiff1d(m.train, hold)
    mean, sd, z = m.plain(use)
    p = m.seen[use][:, ids].astype(float)
    count = p.T @ p
    w = np.sqrt(m.w[use])
    w /= w.sum()
    hit = p.T * w @ p
    total = hit.clip(0.001)
    a = z[use][:, ids].transpose(2, 0, 1)
    wt = w[None, :, None]
    my = tr(a * wt) @ p / total
    mx = tr(my)
    var = tr(a * a * wt) @ p / total - my**2
    vy = var.clip(0.0)
    vx = tr(vy)
    cross = tr(a * wt) @ a / total - my * mx
    rho = (cross / np.sqrt((vx + 0.015) * (vy + 0.015))).clip(-1, 1)
    slope = (cross / (vx + 0.105)).clip(-2, 2)
    bias = my - mx * slope
    err = (vy - 2 * cross * slope + vx * slope**2).clip(0)
    precision = -np.log(0.025 + err)
    quality = (m.quality[use][:, ids] * w[:, None]).sum(0) / (p * w[:, None]).sum(0).clip(0.001)
    raw = mean[ids].T[:, :, None]
    source = tr(raw)
    mu = (raw - DEFAULT[:, None, None]) / TYPICAL[:, None, None]
    size = sd[ids].T[:, :, None]
    gain = tr(size) / size
    delta = (source - raw) / size
    # Error of directly copying an attribute, as well as shifting the
    # reference to the target's own average. A small value often identifies
    # recurring details whose absolute angle/width should be carried across.
    err_copy = (vy - 2 * cross * gain + vx * gain**2).clip(0)
    exact = err_copy + (my - delta - gain * mx) ** 2
    stable = vy - 2 * cross + vx + (my - mx) ** 2
    coherent = np.mean(np.abs(rho), 0)
    p1 = np.tanh(a * 1.4)
    pair = tr(p1 * wt) @ p1 / total
    # All descriptors are known before anyone provides a reference face.
    # Only two affine coefficients and a confidence have to reach the user.
    geo = m.centre[ids] / np.array([64.0, 64.0, 72.0, 0.42, 0.2])
    x, y, length, tilt, bend = geo.T
    script = m.scripts[ids]
    axis = m.axis[ids]

    def d(u):
        return abs(u[:, None] - u)

    def signed(u):
        return u[None, :] - u[:, None]

    columns = [
        slope,
        bias,
        rho,
        precision,
        my,
        mx,
        vy,
        vx,
        coherent,
        pair,
        delta,
        gain,
        np.log(gain),
        1.0 / (0.2 + stable.clip(0)),
        1.0 / (0.2 + exact),
        1.0 / (0.2 + err_copy),
        mu,
        tr(mu),
        np.log(size / FLOOR[:, None, None]),
        count / 40,
        hit,
        quality[None, :],
        quality[:, None],
        axis[:, None],
        axis[None, :],
        axis[:, None] == axis,
        script[:, None] == 0,
        script[None, :] == 0,
        script[:, None] == script,
        d(x),
        d(y),
        d(length),
        d(tilt),
        d(bend),
        length[:, None],
        length[None, :],
        signed(tilt),
        signed(bend),
        *[squeeze for squeeze in np.eye(D)[:, :, None, None]],
    ]
    props = np.stack(np.broadcast_arrays(*columns), -1)
    props = props.transpose(1, 0, 2, 3).clip(-5.0, 5.0).astype("float32")
    return Memory(ids, hold, mean, sd, z, props)


def leave_out(m):
    return [remember(m, m.unique, h) for h in groups(PANEL["train"])]
