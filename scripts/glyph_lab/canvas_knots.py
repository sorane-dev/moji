"""Local CFF proposals for discrete browser antialiasing.

Integrate a first-order normal field over the parts of each curve crossing a
disputed pixel. Propose several solutions of the underdetermined problem,
including moving a single control and simultaneous motion. The sampled
gradient only suggests directions. Chrome evaluates the emitted candidates.
"""

from hashlib import sha256

import numpy as np
from fontTools.pens.recordingPen import replayRecording
from fontTools.pens.svgPathPen import SVGPathPen
from local_curves import UNIT
from precision import SIZE, pieces
from preflight import COORD, strokes

STEPS = 32
WIDTH = 28
MAGNITUDE = (0.032, 0.066, 0.135, 0.24, 0.4, 0.6)
SEED = 81309


def geometry(path):
    commands, points, lines = strokes(path)
    if any(len(k) not in (2, 4) for k in lines):
        raise ValueError("non-cubic segment")
    ids = np.array([r if len(r) == 4 else [r[0], r[0], r[1], r[1]] for r in lines])
    cubic = np.array([len(r) == 4 for r in lines])
    nodes = points / UNIT
    # Coordinate transform into an upright em with an upward positive y.
    t = np.linspace(0.0, 1.0, STEPS + 1)
    omt = 1.0 - t
    B = np.stack([omt**3, 3 * omt**2 * t, 3 * omt * t * t, t**3], axis=1)
    A = np.stack([omt, np.zeros_like(t), np.zeros_like(t), t], axis=1)
    weights = np.where(cubic[:, None, None], B, A)
    p = weights @ nodes[ids]
    a, b = p[:, :-1], p[:, 1:]
    rotation = np.sign((a[:, :, 0] * b[:, :, 1] - a[:, :, 1] * b[:, :, 0]).sum())
    if not rotation:
        raise ValueError("zero-area path")
    d = b - a
    normal = rotation * np.stack([d[:, :, 1], -d[:, :, 0]], axis=2)
    basis = (weights[:, 1:] + weights[:, :-1]) * 0.5
    return commands, points, (ids, basis, 0.5 * (a + b), normal)


def directions(data, count, sites):
    ids, basis, center, normal = data
    out = []
    for size, y, x, sign, gap in sites:
        # The measured browser aligns glyphs on integer baselines.
        unit = 256 / size
        z = np.array([x + 0.5, round(0.88 * size) - y - 0.5]) * unit
        z[1] += (1.0 - 0.88) * 256
        dist = np.abs((center - z) / unit)
        weight = np.prod(np.clip((0.69 - dist) / 0.35, 0.0, 1.0), axis=2)
        g = np.zeros((count, 2))
        contribution = np.einsum(
            "nm,nmi,nmj->nij", weight, basis, normal, optimize=True
        )
        np.add.at(g, ids.ravel(), contribution.reshape(-1, 2))
        scale = np.linalg.norm(g)
        if scale > 1.0e-7:
            out.append(g * (sign * np.sqrt(2 + gap) / scale))
    return np.asarray(out).reshape(-1, count, 2)


def render(commands, points):
    pen = SVGPathPen(None)
    replayRecording([(op, tuple(map(tuple, points[idx]))) for op, idx in commands], pen)
    return pen.getCommands()


def search(path, sites, turn, width=WIDTH):
    if not sites or width < 2:
        raise ValueError("missing active control")
    rng = np.random.default_rng(
        SEED + turn + int.from_bytes(sha256(path.encode()).digest()[:4], "little")
    )
    where = [t[:3] for t in sites]
    span = (0.0, 3.5, 0.0, 1.75, 0.0, 6.0, 0.0)[turn % 7]
    base = pieces(path, SIZE, span, where) if span else path
    commands, points, data = geometry(base)
    fields = directions(data, len(points), sites)
    if not len(fields):
        return [base] if base != path else []
    seen = set()
    result = []
    if base != path:
        result.append(base)
    active = np.flatnonzero(np.max(np.abs(fields), axis=(0, 2)) > 1.0e-5)

    def step(direction, length):
        peak = np.linalg.norm(direction, axis=1).max()
        if peak < 1.0e-8:
            return
        offsets = np.rint(direction * (length * UNIT * COORD / peak)).astype(int)
        key = offsets[active].tobytes()
        if key in seen or not offsets.any():
            return
        seen.add(key)
        result.append(render(commands, points + offsets / COORD))

    total = fields.sum(axis=0)
    for size in MAGNITUDE:
        step(total, size)
    # A single displacement often crosses an AA boundary without changing
    # any other region. Try individual terms before broader perturbations.
    influence = np.linalg.norm(total, axis=1)
    order = active[np.argsort(-influence[active], kind="stable")]
    for j in order[:4]:
        for size in (0.12, 0.36):
            u = np.zeros_like(total)
            u[j] = total[j]
            step(u, size)
    for _ in range(width * 3):
        if len(result) >= width:
            break
        choice = rng.integers(len(fields) + 1)
        v = (fields[choice] if choice < len(fields) else total).copy()
        v[active] *= rng.normal(1.0, 0.85, size=(len(active), 2))
        v[active] *= (rng.random(len(active)) > 0.27)[:, None]
        if rng.random() < 0.20:
            v[:, rng.integers(2)] = 0.0
        step(v, float(rng.choice(MAGNITUDE[1:])) * rng.uniform(0.55, 1.2))
    return result[:width]
