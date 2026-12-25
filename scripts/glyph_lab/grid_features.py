"""Coverage features for a renderer trained on 2,048-unit TrueType masters.

All arguments are derived from the supplied rasters. A partial pixel can carry
a very accurate edge location, especially on a stem. Instead of assuming a
uniform distribution of ink in each cell, integrate several possible edges.
The classifier learns which observations are reliable on curves and joins.
"""

import numpy as np
from scale_data import CONTEXT

ORIGIN = round(0.88 * 256 * 64) / 64


def quantize(points, s, vertical, side=256, units=2048):
    """Map possible edge positions through the native and output 26.6 grids.

    Return the projected positions expressed back in source pixel coordinates,
    and the uncertainty due to snapping to the source's native design grid.
    """
    origin = round(0.88 * side * 64) / 64
    if units not in (1000, 2048):
        raise ValueError("unsupported design grid")
    h = (origin - points if vertical else points) * (units / side)
    ticks = np.rint(h)
    # Scale native design units per em to s * 64 units per em. The font
    # origin and glyph coordinates are independently rounded.
    fixed = np.sign(ticks) * np.floor((np.abs(ticks) * s * 64 + units / 2) / units)
    projected = (round(0.88 * s * 64) - fixed if vertical else fixed) * (
        side / (64.0 * s)
    )
    return projected, np.abs(ticks - h)


def segment(p, v, positive, lower, span, scale, vertical, side=256, units=2048):
    """Integrate the occupied part of a cell over a target pixel interval."""
    edge = p + np.where(positive, v, 1 - v)
    q, error = quantize(edge, scale, vertical, side, units)
    # A rounded edge can move slightly into an adjacent cell. Use signed
    # differences of truncated primitives so the mass is counted only once.
    boundary = (q - lower).clip(0, span)
    a = np.clip(p - lower, 0, span)
    b = np.clip(p + 1 - lower, 0, span)
    flat = v * (b - a)
    sharp = np.where(positive, boundary - a, b - boundary)
    continuous = (edge - lower).clip(0, span)
    alternate = np.where(positive, continuous - a, b - continuous)
    return sharp - flat, alternate - flat, error


def integrate(raw, idx, patch, s):
    """Group signed and absolute contributions at uncertain sites only."""
    if (
        raw.dtype != np.uint8
        or raw.shape[1:] != (256, 256)
        or patch.shape != (len(idx[0]), CONTEXT, CONTEXT)
        or any(len(x) != len(patch) for x in idx)
        or not 16 <= s <= 256
    ):
        raise ValueError("unaligned sample patches")
    out = []
    for i in range(0, len(patch), 4096):
        keys = tuple(x[i : i + 4096] for x in idx)
        out.append(block(keys, patch[i : i + 4096], s))
    return np.concatenate(out) if out else np.empty((0, 30), np.float32)


def block(idx, patch, s, side=256):
    n = len(patch)
    context = patch.shape[-1]
    span = side / s
    _, y, x = idx
    left = (np.stack((y, x), 1)) * span
    origin = np.rint(left + span / 2).astype(int) - context // 2
    pos = origin[:, :, None] + np.arange(context)
    overlap = (
        np.minimum(pos + 1, left[:, :, None] + span) - np.maximum(pos, left[:, :, None])
    ).clip(0, 1)
    # Partial cells, plus full cells touching a sharp boundary in x.
    x0 = patch[:, 1:-1, 1:-1]
    chosen = ((x0 > 0) & (x0 < 255)) | (
        (x0 == 255) & ((patch[:, 1:-1, :-2] == 0) | (patch[:, 1:-1, 2:] == 0))
    )
    item, i, j = np.nonzero(chosen)
    i += 1
    j += 1
    dy = overlap[item, 0, i]
    dx = overlap[item, 1, j]
    use = ((dx > 0) & (dy > 0)) | (
        ((dx > 0) | (dy > 0))
        & (
            (np.abs(pos[item, 0, i] + 0.5 - left[item, 0] - span / 2) < span / 2 + 0.65)
            & (
                np.abs(pos[item, 1, j] + 0.5 - left[item, 1] - span / 2)
                < span / 2 + 0.65
            )
        )
    )
    item, i, j, dx, dy = (k[use] for k in (item, i, j, dx, dy))
    v = patch[item, i, j].astype(np.int16)
    a = patch[item, i - 1, j].astype(np.int16)
    b = patch[item, i + 1, j].astype(np.int16)
    c = patch[item, i, j - 1].astype(np.int16)
    d = patch[item, i, j + 1].astype(np.int16)
    fy = np.abs(a - b)
    fx = np.abs(c - d)
    frac = np.where(v == 255, 1.0, v / 256.0)
    weight = 256 / span**2

    def total(contribution):
        return np.bincount(item, weights=contribution, minlength=n)

    support = dx * dy / span**2
    fields = [
        total(support * (v < 255) * v / 255),
        total(support * (v < 255)),
        total(support * (fy + fx) / 255),
        total(support * np.minimum(fy, fx) / 255),
    ]
    for k, active, forward, ortho, along, u, w in (
        (0, fy > fx, a > b, dx, i, c, d),
        (1, fx >= fy, c > d, dy, j, a, b),
    ):
        diff, cont, error = segment(
            pos[item, k, along], frac, forward, left[item, k], span, s, k == 0, side
        )
        good = active & (error < 1e-6)
        same = (u == v) | (w == v)
        pure = good & same
        main = ortho * weight
        part = diff * main
        off = cont * main
        straight = part * pure
        fields.extend(
            [
                total(straight),
                total(part * good),
                total(part * active),
                total(off * pure),
                total(off * active),
                total(abs(straight)),
                total(abs(part * good)),
                total(abs(part * active)),
                total(abs(off * active)),
                total(main * pure) / 256,
                total(main * good) / 256,
                total(main * active) / 256,
                total(main * error * active) / 256,
            ]
        )
    return np.stack(fields, axis=1).astype(np.float32)


def candidates(area, features):
    if features.shape != (len(area), 30):
        raise ValueError("wrong grid feature count")
    # Correction of the fractional coverage's 255 versus 256 normalization.
    a = area + area / 255 - features[:, 0]
    return np.stack([a + features[:, 4 + j] + features[:, 17 + j] for j in range(5)], 1)


def encode(raw, s, net, *, limit=None, rng=None):
    """Build features independent of the target grid and glyph names."""
    from critical import sensitive, windows
    from scale_data import crops
    from scale_net import predict

    patch, info, idx, area = crops(raw, s, limit=limit, rng=rng)
    rendered, noise = predict(net, patch, info)
    grid = integrate(raw, idx, patch, s)
    values = area[idx]
    estimates = candidates(values, grid)
    votes = np.column_stack(
        (
            (values - 127.5),
            (rendered - 127.5),
            (rendered - 127.5) / noise,
            estimates - 127.999,
        )
    )
    # Preserve exact integer and quarter-coverage evidence alongside continuous
    # estimates. In particular a half-filled horizontal stem often lands at 128.
    residual = estimates - 4 * np.rint(estimates / 4)
    patch3 = windows(area, idx)
    context = np.delete(patch3, 4, axis=1) / 127.5 - 1.0
    footprint = np.array(
        [
            np.log2(s / 32.0),
            s / 128,
            16 / s,
            round(0.88 * s * 64) - 0.88 * s * 64,
            (s % 32) / 32.0,
            (s % 4) / 4.0,
        ]
    )
    features = np.concatenate(
        [
            np.tanh(votes / 3),
            np.arcsinh(votes),
            np.tanh(votes * 8),
            noise[:, None],
            np.arcsinh(grid),
            np.abs(residual),
            np.exp(-30 * np.abs(residual)),
            context,
            sensitive(patch3)[:, None],
            info[:, :2],
            np.broadcast_to(footprint, (len(idx[0]), len(footprint))),
        ],
        axis=1,
    )
    return features.astype(np.float32), idx, area
