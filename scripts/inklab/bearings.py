"""Predict four independent sidebearings using directional negative space.

Each regression sees just one leading/trailing edge, in the reading
direction, and summaries of the opposite edge. No code point embeddings.
The optional calibration step fits a small residual to measured letters of
the requested typeface. Pair adjustments are purposely kept separate.
"""

from functools import lru_cache
import json
import unicodedata as ud

import numpy as np

from bearings_data import PROBES, shapes, adjustments
from print_data import Face
from sources import hash_of


def margins(img):
    """Subpixel exterior edges. An empty scanline has no voting contour."""
    covered = img >= 128
    empty = ~covered.any(-1)
    first = covered.argmax(-1)
    previous = (first - 1).clip(0)
    at = np.take_along_axis(img, first[..., None], axis=-1)[..., 0] / 255.0
    left = np.take_along_axis(img, previous[..., None], axis=-1)[..., 0] / 255.0
    first = first + 1.0 - at - np.where(first > 0, left, 0)
    return np.where(empty, 1.0e3, first) / 128.0


def describe(images, text, vertical):
    if len(images) != len(text) or images.shape[1:] != (128, 128):
        raise ValueError("expected 128-square samples")
    values = []
    for start in range(0, len(text), 48):
        q = images[start : start + 48]
        chars = text[start : start + 48]
        if vertical:
            q = q.transpose(0, 2, 1)
        # In each direction measure the leading edge and the reflected
        # trailing edge. Rows retain their perpendicular coordinate.
        x = np.stack([q, q[:, :, ::-1]], 1).astype("float32").reshape(-1, 128, 128)
        coord = (np.arange(128, dtype="float32") + 0.5) / 128.0
        profile = margins(x).astype("float32")
        rim = profile.min(-1)
        if np.any(rim > 1.0):
            raise ValueError("空白の字の側面は測れません")
        density = x / 255.0
        mass = density.sum((-1, -2))
        a = density.sum(-1) / mass[:, None]
        b = density.sum(-2) / mass[:, None]
        cy = a @ coord
        cx = b @ coord
        ry = np.sqrt(np.maximum(0.0, a @ (coord**2) - cy**2))
        rx = np.sqrt(np.maximum(0.0, b @ (coord**2) - cx**2))
        nearest = profile - rim[:, None]
        part = nearest < 1.0
        local = np.where(part, nearest, 0.0)
        span = part.sum(-1).clip(min=1)
        ink = mass / 128**2

        def opposite(v):
            return v.reshape(-1, 2)[:, ::-1].reshape(-1)

        width = 1.0 - rim - opposite(rim)
        length = np.abs(np.diff(density, axis=-1)).sum((1, 2)) / 128**2
        cross = np.abs(np.diff(density, axis=-2)).sum((1, 2)) / 128**2
        main = [
            rim,
            opposite(rim),
            width,
            ink,
            cx,
            cy,
            rx,
            ry,
            span / 128,
            length,
            cross,
            local.sum(-1) / span,
            1.0 / (1.0 + width),
            np.log(ink + 0.008),
            length / (ink + 0.01),
            cross / (ink + 0.01),
        ]
        more = []
        for rate in (0.015, 0.05, 0.14):
            cap = np.exp(-nearest / rate)
            main.extend((cap.sum(-1) / span, cap.mean(-1)))
            more.extend((cap @ coord / 128.0, cap @ ((coord - 0.5) ** 2) / 128.0))
        # Envelope of parabolas as the normal approaches the margin.
        # Large radii count even a remote projecting stroke, whereas
        # small radii see an opening in a bowl or between brush ends.
        gap = (coord[None, :] - coord[:, None]) ** 2
        for radius in (0.065, 0.22, 0.60):
            envelope = (
                (nearest[:, None, :] + gap[None, :, :] / (2 * radius)).min(-1).clip(0.0, 0.55)
            )
            center = envelope[:, 24:-24]
            main.extend((envelope.mean(-1), center.mean(-1), envelope.std(-1)))
            more.extend(envelope.reshape(len(envelope), 8, 16).mean(-1).T)
            more.extend(
                (
                    np.maximum(0.0, 0.04 - envelope).mean(-1),
                    np.maximum(0.0, 0.12 - envelope).mean(-1),
                )
            )
        k = np.array([ord(c) >= 0x30A0 for c in chars]).repeat(2)
        mark = np.array([len(ud.normalize("NFD", c)) > 1 for c in chars]).repeat(2)
        small = np.array(
            [c in "ぁぃぅぇぉっゃゅょゎゕゖァィゥェォッャュョヮヵヶ" for c in chars]
        ).repeat(2)
        side = np.arange(len(x)) % 2
        basic = [k, mark, small, side, np.full(len(x), float(vertical))]
        # Numerical covariates for the style-specific random effects.
        style = np.stack(
            [
                rim,
                width,
                ink,
                cy,
                rx,
                ry,
                main[16],
                main[17],
                main[19],
                main[24],
                k,
                mark,
                small,
                side,
            ],
            1,
        )
        tail = []
        for bit in (2 * side - 1, np.where(k, 1.0, -1.0), np.where(mark, 1.0, -1.0)):
            tail.extend((bit[:, None] * style[:, :10]).T)
        out = np.stack([*main, *more, *basic, *tail], 1)
        values.append((out.reshape(len(chars), 2, -1), style.reshape(len(chars), 2, -1)))
    return tuple(np.concatenate(a) for a in zip(*values, strict=True))


def ridge(x, truth, penalty, weight):
    m = np.average(x, weights=weight, axis=0)
    s = np.sqrt(np.average((x - m) ** 2, weights=weight, axis=0)).clip(1.0e-4)
    z = ((x - m) / s).clip(-4.5, 4.5)
    avg = np.average(truth, weights=weight)
    h = z.T * weight
    coef = np.linalg.solve(h @ z + penalty * np.eye(z.shape[-1]), h @ (truth - avg))
    return dict(mean=m, scale=s, offset=avg, coef=coef)


def linear(model, x):
    return ((x - model["mean"]) / model["scale"]).clip(-4.5, 4.5) @ model["coef"] + model["offset"]


def learn(examples, penalty):
    weights = []
    x = []
    y = []
    u = []
    groups = [q[0] for q in examples]
    for family, f, v, t in examples:
        # Total mass of a provenance group is the same for every group.
        weights.append(np.ones(t.size) / (groups.count(family) * t.size))
        x.append(f.reshape(t.size, -1))
        y.append(t.flatten())
        u.append(v.reshape(t.size, -1))
    x = np.vstack(x)
    y = np.concatenate(y)
    u = np.vstack(u)
    w = np.concatenate(weights) * 512.0
    model = ridge(x, y, penalty, w)
    mean = np.average(u, weights=w, axis=0)
    scale = np.sqrt(np.average((u - mean) ** 2, weights=w, axis=0)).clip(1.0e-5)
    model.update(center=mean, sigma=scale)
    return model


def kernel(a, b, mode):
    # Learned residual basis, anchored at a single face. The mean shift,
    # response to exterior space and style-specific edges are independent.
    r = a[:, 0:1] @ b[:, 0:1].T
    outer = 1.0 + 0.55 * r
    if mode == "flat":
        return np.ones_like(r)
    if mode == "rim":
        return outer
    sides = 0.14 * (a[:, 12:] @ b[:, 12:].T)
    shared = 0.07 * (a[:, :10] @ b[:, :10].T)
    dist = np.sum((a[:, None, :10] - b[None, :, :10]) ** 2, axis=2)
    return outer + sides + shared + 0.54 * np.exp(-dist / 16.0)


def raw(model, x, u, reference=None, mode="shared", penalty=1.0):
    initial = linear(model, x)
    if reference is None:
        return initial
    rx, ru, ry = reference

    def norm(z):
        return (
            ((z - model["center"]) / model["sigma"])
            .clip(-3.0, 3.0)
            .reshape(-1, len(model["sigma"]))
        )

    a, b = norm(u), norm(ru)
    cross = kernel(a, b, mode)
    cov = kernel(b, b, mode)
    weight = np.linalg.solve(cov + np.eye(len(b)) * penalty, (ry - linear(model, rx)).reshape(-1))
    return initial + (cross @ weight).reshape(initial.shape)


def baseline(x, reference):
    features, _, truth = reference
    fit = features[..., 0] * 1000.0 + truth
    return np.mean(fit) - x[..., 0] * 1000.0


def safe(x, z, margin=16.0):
    # Use an optical minimum on each outside edge and preserve a positive
    # advance. This may open a pair the model would otherwise have closed.
    return np.maximum(z, margin - x[..., 0] * 1000.0).clip(-290.0, 125.0)


@lru_cache(maxsize=2)
def models(folder, stamp):
    cfg = json.loads((folder / "config.json").read_text())
    if cfg["sha"] != hash_of(folder / "weights.npz"):
        raise ValueError("字送りのモデルの版が違います")
    with np.load(folder / "weights.npz") as z:
        return [({k: v[j] for k, v in z.items()}, opt) for j, opt in enumerate(cfg["parameters"])]


def calibrate(file, letters=PROBES, index=0, alternate=None):
    # Read only the requested measurement glyphs. Never fall back to a
    # proportional companion unless the caller explicitly supplied one.
    family = shapes(file, index)
    sibling = shapes(alternate, index) if alternate else None
    pen = Face(file, index=index)
    calibrations = []
    for v in (False, True):
        ids, w, available, _, _ = adjustments(family, letters, v, sibling)
        if not available.all() or np.max(abs(w)) < 1.0:
            calibrations.append(None)
            continue
        images = np.stack([pen.draw_gid(int(k)) for k in ids])
        calibrations.append((*describe(images, letters, v), w))
    return calibrations


def predict(root, text, images, calibrations=None, margin=16.0):
    folder = root / "bearings"
    models_by_axis = models(folder, (folder / "weights.npz").stat().st_mtime_ns)
    shifts = []
    for i, (model, params) in enumerate(models_by_axis):
        x, u = describe(images, text, i == 1)
        ref = calibrations[i] if calibrations else None
        pred = raw(model, x, u, ref, params["kernel"], params["shrink"])
        shifts.append(safe(x, pred, margin))
    return np.stack(shifts, 1)


def integer_shift(pair):
    # For GPOS reconstruction, round the position and advance separately.
    return int(round(float(pair[0]))), int(round(float(pair[0] + pair[1])))
