"""Infer a small, inspectable set of pen corrections from a practice sheet.

There is one regression per role. Never fit to the letters being drawn.
Only the 16 demonstration glyphs set the frozen synthesizer's hand.
Cross-validation removes a complete character from the regression, not
from the conditioning panel of that frozen generator.
"""

import numpy as np

from tip_matrix import encode
from tip_serif import decode
from tip_serif_path import wing
from tip_serif_test import shoulder
from tip_transfer_test import height
from tip_exam import measure


def registered(m, v, f, g):
    """Measure a reference in coordinates of the input opening.

    Change the width of the stem while preserving the rise above the edge.
    Reparameterize by distance. This procedure is only used on the examples.
    """
    u = v.astype(np.float64)
    w1 = f[:, 3]
    w0 = g[:, 3]
    u[:, :, 1] += np.clip(u[:, :, 1] / (0.5 * w0[:, None]), -1, 1) * ((w1 - w0) * 0.5)[:, None]
    u[:, :, 0] *= (f[:, 2] / g[:, 2])[:, None]
    t = np.c_[np.zeros(len(u)), np.cumsum(np.linalg.norm(np.diff(u, axis=1), axis=2), 1)]
    for item, tau in zip(u, t):
        x = np.linspace(0, tau[-1], 97)
        for k in range(2):
            item[:, k] = np.interp(x, tau, item[:, k])
    u[:, 0, 1] = w1 / 2
    u[:, -1, 1] = -w1 / 2
    return (encode(u, f) - m.mean) @ m.basis.T / (m.scale**0.76)


def subset(d, s):
    return {k: v[s] for k, v in d.items()}


def regress(z, y, ridge=1.2):
    """Local affine predictor with built-in shrinkage on the slopes."""
    coord = z[:, :12].astype(np.float64)
    mean = coord.mean(0)
    scale = np.maximum(coord.std(0), 0.15)
    x = (coord - mean) / scale
    penalty = ridge * (len(x) + 12)
    kernel = np.linalg.solve(x.T @ x + penalty * np.eye(12), x.T)
    offset = y.mean(0, dtype=np.float64)
    weights = kernel @ (y - offset)
    return dict(mean=mean, scale=scale, weights=weights, offset=offset)


def correction(z, fit):
    x = np.clip((z[:, :12] - fit["mean"]) / fit["scale"], -3, 3)
    return fit["offset"] + x @ fit["weights"]


def alternatives(d, idx, test, ridge):
    z = d["z"][test]
    single = d["kind"][0] != 0
    frames = [z]
    if not single:
        frames.append(d["z1"][test])
    for k in ["z"] if single else ["z", "z1"]:
        err = d["registered"][idx] - d[k][idx]
        fitted = regress(d["z"][idx], err, ridge)
        frames.append(d[k][test] + correction(z, fitted))
    return np.stack(frames, axis=1).astype(np.float32)


def errors(m, d, codes):
    n, models, _ = codes.shape
    f, g, goal = (np.repeat(d[k], models, axis=0) for k in ("f", "g", "goal"))
    k = d["kind"][0]
    kind = np.full(n * models, k, dtype=np.int32)
    path = decode(m, codes.reshape(-1, 40), f)
    v = measure(path, goal)
    h = abs(height(path, f, kind) - height(goal, g, kind))
    if k == 0:
        mass = abs(wing(path, f[:, 3]) - wing(goal, g[:, 3])) / 100.0
        score = 0.60 * v[:, 0] + 0.80 * h + 0.45 * mass + 0.22 * v[:, 2] + 0.22 * shoulder(path, f)
    else:
        score = v[:, 0] + 0.20 * h + 0.17 * v[:, 2]
    return score.reshape(n, models)


def learn(m, practice, k, limit=32, ridge=1.2):
    row = practice["kind"] == k
    if limit == 16:
        row &= practice["letter"] < 16
    d = subset(practice, row)
    count = int(row.sum())
    if count < 4 or len(np.unique(d["letter"])) < 3:
        return None
    d["registered"] = registered(m, d["goal"], d["f"], d["g"]) if k == 0 else d["code"]
    z = d["z"]
    n = 2 if k == 0 else 1
    out = np.empty((count, 2 * n, 40), np.float32)
    for ch in np.unique(d["letter"]):
        use = d["letter"] == ch
        out[use] = alternatives(d, ~use, use, ridge)
    cv = errors(m, d, out)
    return dict(
        labels=d["letter"],
        score=cv,
        count=count,
        kind=k,
        base=regress(z, d["registered"] - z, ridge),
        shaped=regress(z, d["registered"] - d["z1"], ridge) if k == 0 else None,
    )


def weight(fit, temperature=2.5):
    score = fit["score"].mean(0)
    prob = np.exp((score.min() - score) / temperature)
    return prob / prob.sum()


def combine(fit, p):
    """Collapse the corrections to one affine map and one neural gate."""
    out = fit["base"].copy()
    if fit["kind"] == 0:
        out["gate"] = float(p[1] + p[3])
        for name in ["offset", "weights"]:
            out[name] = p[2] * fit["base"][name] + p[3] * fit["shaped"][name]
    else:
        out["gate"] = 0.0
        for name in ["offset", "weights"]:
            out[name] = p[1] * fit["base"][name]
    out["mix"] = p
    return out


def apply(z, shaped, style):
    if style is None:
        return z
    value = z + style["gate"] * (shaped - z) + correction(z, style)
    return value.astype(np.float32)


def taper(m, scale=16):
    # Fade displacement over the first and last 16 intervals, then
    # project back to the learned basis. This is not a fixed serif shape.
    t = np.arange(97)
    q = np.minimum(1.0, np.minimum(t, 96 - t) / scale)
    fade = q * q * (3 - 2 * q)
    norm = m.scale**0.76
    return ((m.basis * np.repeat(fade, 2)) @ m.basis.T) * norm[:, None] / norm[None, :]


def guide(m, practice, k, limit=32, soft=True):
    fit = learn(m, practice, k, 16 if k == 0 else limit)
    if fit is None:
        return None
    result = combine(fit, weight(fit))
    result["count"] = fit["count"]
    result["cost"] = fit["score"].mean(0)
    if soft:
        transform = taper(m)
        result["offset"] = result["offset"] @ transform
        result["weights"] = result["weights"] @ transform
    return result


def adjust(k, z, shaped, guides):
    out = z.copy()
    for i, style in enumerate(guides):
        view = k == i
        if style is not None and view.any():
            out[view] = apply(z[view], shaped[view], style)
    return out
