"""Allocate a fixed amount of ink between the two principal directions.

The lineal-path function (Lu & Torquato, Phys Rev A 45, 922, 1992)
measures the probability that a test segment is wholly inside a phase.
Here we use an axis-specific, grey-scale, conditional analogue: take the
minimum coverage on a straight segment and normalize by total coverage.
No segmentation or labelling of the target strokes is needed.
"""

import numpy as np

from letter import raster
from polish import winding
from swelling import line_values, project

STEPS = (2, 3, 4, 5, 6, 8, 10, 13)
GRID = np.linspace(-1.5, 1.5, 9)


def survival(ink, steps=STEPS):
    x = np.asarray(ink)
    if x.ndim != 3 or x.shape[-1] != x.shape[-2]:
        raise ValueError("square glyphs required")
    amount = x.sum((1, 2), dtype="float64").clip(1.0)
    out = []
    for axis in (x, x.transpose(0, 2, 1)):
        h = axis
        values = []
        for s in range(2, max(steps) + 1):
            h = np.minimum(h[:, :, :-1], axis[:, :, s - 1 :])
            if s in steps:
                values.append(h.sum((1, 2), dtype="float64") / amount)
        out.append(np.stack(values, 1))
    return np.stack(out, 1)


def response(images):
    return np.concatenate([survival(images[j : j + 64]) for j in range(0, len(images), 64)])


def signature(x):
    # Horizontal probes respond to the breadth of near-vertical stems.
    return x[:, 0] - x[:, 1]


def diagnostics(images, goal):
    a = response(images)
    b = response(goal)
    dif = signature(a) - signature(b)
    return dict(
        lineal=np.abs(a - b).mean((1, 2)) * 100,
        stress_pp=np.abs(dif).mean(1) * 100,
        stress_bias=dif.mean(1) * 100,
    )


def rounded(paths):
    return [(ops, (v / 0.128).round().astype("float32") * 0.128) for ops, v in paths]


def move(paths, shift):
    # First variation of area dA = integral (dp.n) ds. Choose the two
    # offsets so that dA vanishes separately for each glyph.
    if abs(shift) < 0.012:
        return paths
    sign = winding(paths)
    info = [line_values(ops, p, sign) for ops, p in paths]
    lengths = sum((meta[2] ** 2).T @ meta[-1] for meta in info if meta is not None)
    if not isinstance(lengths, np.ndarray) or lengths.sum() < 5:
        return paths
    adjustments = shift * np.array([lengths[1], -lengths[0]]) / lengths.sum()
    result = []
    for (ops, p), meta in zip(paths, info, strict=True):
        if meta is None:
            result.append((ops, p))
            continue
        travel = meta[2] ** 2 @ adjustments
        result.append((ops, project(meta, p, travel)))
    return result


def calibrate(paths, images):
    expectation = survival(images)
    before = [rounded(q) for q in paths]
    gains = []
    for value in GRID:
        ink = raster([move(q, value) for q in before])
        curve = survival(ink)
        # Robustly average per-glyph errors; scripts differ in bearing.
        diff = signature(curve) - signature(expectation)
        loss = np.sqrt((diff**2).mean(1) + 0.000225)
        gains.append(float(loss.mean()) + 0.0015 * value**2)
    index = int(np.argmin(gains))
    pick = float(GRID[index])
    if 0 < index < len(GRID) - 1:
        a, b, c = gains[index - 1 : index + 2]
        residual = (a - c) * 0.5 / max(0.00001, a + c - 2 * b)
        pick += (GRID[1] - GRID[0]) * np.clip(residual, -0.5, 0.5)
    reliability = np.clip((gains[len(GRID) // 2] - min(gains)) / 0.003, 0.0, 1.0)
    final = float(pick * reliability)
    return dict(offset=final, grid=GRID.tolist(), scores=gains, trust=float(reliability))


def fit(proof, refs):
    from print_data import REF, KREF

    text = (REF + KREF)[: len(refs)]
    _, q, _ = proof.render(text, engine="budget")
    first = calibrate(q[: len(REF)], refs[: len(REF), ..., 0])
    other = (
        calibrate(q[len(REF) :], refs[len(REF) :, ..., 0])
        if len(refs) > len(REF)
        else dict(offset=0.0, trust=0.0)
    )
    return [first, other]
