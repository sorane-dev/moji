"""Learn a short sequence of signed turns and the spans between them.

A single fitter handles every script, stroke class, and number of joins.
The practice contours give the local coordinate system. A continuous pen
supplies the pose of each individual letter, without seeing its print.
"""

from collections import Counter
from pathlib import Path
import json
import numpy as np

from tip_edge_read import SLOPES


def sign(row):
    return "".join("+" if e[7] > 0 else "-" for e in row["turns"])


def plate(points, f):
    x, y = points.transpose(2, 0, 1)
    n, k = x.shape
    reach = x.max(1)
    w = f[:, 3]
    top = -y.min(1) - 0.5 * w
    lower = y.max(1) - 0.5 * w
    probes = []
    for slope in SLOPES:
        z = x + slope * y
        mass = np.exp((z - z.max(1, keepdims=True)) * 0.5)
        probes.append((y * mass).sum(1) / mass.sum(1))
    spread = np.exp((x - reach[:, None]) / 5)
    spread /= spread.sum(1, keepdims=True)
    breadth = np.sqrt((spread * (y - (y * spread).sum(1, keepdims=True)) ** 2).sum(1))
    p = np.linspace(0, 1, 97)[None, :]
    pos = y - w[:, None] * (0.5 - p)
    horiz = x - reach[:, None] * np.sin(p * np.pi)
    return np.c_[
        0.42 * w,
        0.5 * f[:, 2],
        1.8 * top,
        1.2 * lower,
        1.5 * breadth,
        0.35 * np.stack(probes, 1),
        0.7 * horiz[:, 3::4],
        0.6 * pos[:, 3::4],
    ]


def ridge(features, labels, regularization):
    a = features.astype(float)
    mu = a.mean(0)
    v = a - mu
    z = labels.astype(float).reshape(len(a), -1)
    bias = z.mean(0)
    reg = np.eye(a.shape[1]) * regularization**2 * len(a)
    beta = np.linalg.solve(v.T @ v + reg, v.T @ (z - bias))
    return mu, bias, beta


def fit(root, name, k, panel, damping=4.0):
    data = json.loads((Path(root) / "nibs/edge/panel" / (name + ".json")).read_text())["pairs"]
    role = np.flatnonzero(panel["kind"] == k)
    if len(role) < 6:
        return None
    signature, n = Counter(sign(data[j]) for j in role).most_common(1)[0]
    if not 2 <= len(signature) <= 6 or n < 6 or n / len(role) < 0.68:
        return None
    use = np.array([j for j in role if sign(data[j]) == signature])
    if len(np.unique(panel["letter"][use])) < 4:
        return None
    knots = np.array([data[j]["turns"] for j in use])
    # Reject partial observations at a splice and vanishing spans.
    enough = np.diff(knots[:, :, 0], axis=1).min(1) > 0.7
    use = use[enough]
    knots = knots[enough]
    if len(use) < 6:
        return None
    g = panel["g"][use].astype(float)
    p = panel["goal"][use].astype(float)
    profile = np.array([data[j]["lines"] for j in use])
    knots, profile, signs = subdivide(knots, profile, g, p)
    width = g[:, 3] * 0.5
    d = p[:, :, 0].max(1)
    n, t = knots.shape[:2]
    labels = knots[:, :, 1:3].copy()
    # Estimate which side, if any, moves with changing stem thickness.
    ratio = labels[:, :, 1] / width[:, None]
    center = np.median(ratio, axis=0)
    side = np.clip(center, -1, 1)
    side = np.where(np.mean(ratio <= -0.95, axis=0) > 0.90, -1.0, side)
    side = np.where(np.mean(ratio >= 0.95, axis=0) > 0.90, 1.0, side)
    side = np.where(np.std(ratio, 0) < 0.34, side, np.where(abs(side) == 1, side, 0))
    labels[:, :, 0] -= d[:, None]
    labels[:, :, 1] -= width[:, None] * side
    mapping = ridge(plate(p, g), labels, damping)
    points = np.zeros((n, t + 2, 2))
    points[:, 0, 1] = width
    points[:, -1, 1] = -width
    points[:, 1:-1] = knots[:, :, 1:3]
    chord = np.diff(points, axis=1)
    angle = np.arctan2(chord[:, :, 1], chord[:, :, 0])
    incoming = knots[:, :, 3:5]
    outgoing = knots[:, :, 5:7]
    left = np.concatenate([g[:, None, 4:6], outgoing], 1)
    right = np.concatenate([incoming, -g[:, None, 6:8]], 1)
    offsets = []
    for tangent in [left, right]:
        a = np.arctan2(tangent[:, :, 1], tangent[:, :, 0]) - angle
        offsets.append(np.arctan2(np.sin(a), np.cos(a)))
    rotation = np.stack(offsets, 2)
    lines = (profile.mean(0) > 0.84) & (np.median(abs(rotation), 0).max(1) < 0.045)
    lengths = handles(points, left, right, knots[:, :, 0], p)
    return {
        "signature": signature,
        "signs": signs,
        "lines": lines,
        "side": side,
        "mu": mapping[0],
        "bias": mapping[1],
        "beta": mapping[2],
        "rotation": np.median(rotation, 0),
        "lengths": np.median(lengths, 0),
        "dev": labels.std(0),
        "count": n,
        "used": use,
    }


def handles(points, left, right, at, master):
    """Two dimensionless Bézier handle lengths per span, estimated on print."""
    z = np.column_stack([np.zeros(len(at)), at, np.full(len(at), 96)])
    a = points[:, :-1]
    q = points[:, 1:]
    vec = q - a
    length = np.linalg.norm(vec, axis=2, keepdims=True).clip(1)
    tau = np.linspace(0.1, 0.9, 9)[None, None, :]
    g = z[:, :-1, None] * (1 - tau) + z[:, 1:, None] * tau
    i = g.astype(np.int32).clip(0, 95)
    t = (g - i)[:, :, :, None]
    j = np.arange(len(at))[:, None, None]
    y = (master[j, i] * (1 - t) + master[j, i + 1] * t - a[:, :, None, :]) / length[:, :, None, :]
    direction = vec / length
    u, v = left[:, :, None, :], right[:, :, None, :]
    tau = np.broadcast_to(tau, g.shape).copy()[:, :, :, None]

    def dot(x, y):
        return (x * y).sum(axis=(2, 3))

    base = direction[:, :, None, :]
    for _ in range(4):
        s = 1 - tau
        x = u * 3 * s * s * tau
        z = -v * 3 * s * tau * tau
        w = y - base * (tau**2 * (1 + 2 * s))
        aa, bb, ab = dot(x, x) + 0.018, dot(z, z) + 0.018, dot(x, z)
        ax, bx = dot(x, w) + 0.006, dot(z, w) + 0.006
        det = aa * bb - ab**2
        c = ((ax * bb - ab * bx) / det).clip(0.12, 0.88)
        e = ((bx * aa - ab * ax) / det).clip(0.12, 0.88)
        l = c[:, :, None, None] * u
        r = base - e[:, :, None, None] * v
        pred = 3 * s * s * tau * l + 3 * s * tau**2 * r + tau**3 * base
        speed = 3 * (s * s * l + 2 * s * tau * (r - l) + tau * tau * (base - r))
        tau = np.clip(
            tau
            + ((y - pred) * speed).sum(3, keepdims=True)
            / np.maximum(0.04, (speed**2).sum(3, keepdims=True)),
            0,
            1,
        )
    return np.stack([c, e], 2)


def project(p, f, rule):
    z = plate(p, f)
    xy = (rule["bias"] + (z - rule["mu"]) @ rule["beta"]).reshape(len(z), -1, 2)
    half = f[:, 3] * 0.5
    xy[:, :, 0] += p[:, :, 0].max(1, keepdims=True)
    xy[:, :, 1] += half[:, None] * rule["side"]
    return xy


def program(p, f, rule):
    xy = project(p, f, rule)
    n, t = xy.shape[:2]
    points = np.zeros((n, t + 2, 2))
    points[:, 0, 1] = f[:, 3] * 0.5
    points[:, -1, 1] = -f[:, 3] * 0.5
    points[:, 1:-1] = xy
    for j, i, vec, line in [
        (1, 0, f[:, 4:6], rule["lines"][0]),
        (-2, -1, f[:, 6:8], rule["lines"][-1]),
    ]:
        if line:
            step = ((points[:, j] - points[:, i]) * vec).sum(1).clip(3)
            points[:, j] = points[:, i] + vec * step[:, None]
    a, b = points[:, :-1], points[:, 1:]
    chord = b - a
    angle = np.arctan2(chord[:, :, 1], chord[:, :, 0])
    r = angle[:, :, None] + rule["rotation"][None, :, :]
    tan = np.stack([np.cos(r), np.sin(r)], axis=3)
    tan[:, 0, 0] = f[:, 4:6]
    tan[:, -1, 1] = -f[:, 6:8]
    for j in np.flatnonzero(rule["signs"] == 0):
        mean = tan[:, j, 1] + tan[:, j + 1, 0]
        mean /= np.maximum(0.0001, np.linalg.norm(mean, axis=1, keepdims=True))
        tan[:, j, 1] = tan[:, j + 1, 0] = mean
    lengths = rule["lengths"] * np.linalg.norm(chord, axis=2, keepdims=True)
    h = tan * lengths[:, :, :, None]
    u = a + h[:, :, 0]
    v = b - h[:, :, 1]
    linear = rule["lines"]
    u[:, linear] = a[:, linear] + chord[:, linear] / 3
    v[:, linear] = b[:, linear] - chord[:, linear] / 3
    ctrl = np.stack([a, u, v, b], axis=2)
    return ctrl


def sample(ctrl):
    from tip_arcs import bez

    coeff = bez(np.arange(25) / 24)
    xy = coeff @ ctrl
    x = np.concatenate([xy[:, 0, :1], xy[:, :, 1:].reshape(len(ctrl), -1, 2)], 1)
    lengths = np.linalg.norm(np.diff(x, axis=1), axis=2)
    times = np.column_stack([np.zeros(len(x)), np.cumsum(lengths, 1)])
    ok = (x[:, 1:-1, 0].min(1) >= 0) & (
        np.linalg.norm(ctrl[:, :, 3] - ctrl[:, :, 0], axis=2).min(1) > 1.5
    )
    t = np.linspace(0, 1, 97)
    out = np.zeros((len(x), 97, 2))
    for i in range(len(x)):
        for j in range(2):
            out[i, :, j] = np.interp(t * times[i, -1], times[i], x[i, :, j])
    return out, ok


def midway(at, path):
    """Smooth subdivision at the arc-length midpoint of a compound bend."""
    ids = np.arange(len(at))[:, None]

    def sample(s):
        i = np.clip(s.astype(int), 0, 95)
        return path[ids, i] + (path[ids, i + 1] - path[ids, i]) * (s - i)[:, :, None]

    gap = np.diff(at, axis=1)
    u = at[:, :-1] + gap * 0.5
    s = np.minimum(1.1, 0.2 * gap)
    vec = sample(u + s) - sample(u - s)
    tangent = vec / np.maximum(0.0001, np.linalg.norm(vec, axis=2, keepdims=True))
    return np.concatenate(
        [u[:, :, None], sample(u), tangent, tangent, np.zeros_like(u[:, :, None])], 2
    )


def subdivide(knots, profile, g, p, threshold=0.62):
    n, t = knots.shape[:2]
    points = np.zeros((n, t + 2, 2))
    points[:, 0, 1] = g[:, 3] * 0.5
    points[:, -1, 1] = -g[:, 3] * 0.5
    points[:, 1:-1] = knots[:, :, 1:3]
    vec = np.diff(points, axis=1)
    chord = np.linalg.norm(vec, axis=-1)
    at = np.column_stack([np.zeros(n), knots[:, :, 0], np.full(n, 96)])
    mid = midway(at, p)
    center = 0.5 * (points[:, 1:] + points[:, :-1])
    amt = np.linalg.norm(mid[:, :, 1:3] - center, axis=-1) / np.maximum(1, chord)
    bend = np.median(amt, 0)
    choice = np.flatnonzero(
        (bend > threshold * 0.2) & (profile.mean(0) < 0.84) & (np.median(chord, 0) > 40)
    )
    choice = choice[np.argsort(-bend[choice])[: 6 - t]]
    parts = []
    flags = []
    indices = []
    for j in range(t + 1):
        if j in choice:
            parts.append(mid[:, j])
            flags.append(profile[:, j])
            indices.append(0.0)
        flags.append(profile[:, j])
        if j < t:
            parts.append(knots[:, j])
            indices.append(np.sign(knots[0, j, -1]))
    return np.stack(parts, 1), np.stack(flags, 1), np.array(indices)
