"""Measure black distribution and directional ink continuity on a common body.

The expected change for a new face is inferred from the support letters.
We estimate independent regression priors for each response in each of the
two source cuts. No character IDs or style names enter the regressor.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np

from print_data import REF, indices, matrix, coverage
from sources import FACES, CHARS, ROOT

SHIFTS = ((2, 0), (0, 2), (5, 0), (0, 5))
MORE = ((1, 0), (0, 1), (3, 3), (-3, 3), (9, 0), (0, 9), (18, 0), (0, 18))
# Natural units. Five spatial moments and four directional correlations.
SCALE = np.array([0.048, 0.92, 0.92, 0.84, 0.84, 0.044, 0.032, 0.032, 0.038, 0.038])


def shifted(q, a, dx, dy):
    if dx < 0:
        q = q[..., ::-1]
        dx = -dx
    f = q[:, : 128 - dy, : 128 - dx]
    g = q[:, dy:, dx:]
    return np.einsum("ijk,ijk->i", f, g, dtype=np.float64) / a


def measure(images, more=False):
    masks = np.asarray(images)
    if masks.ndim != 3 or masks.shape[1:] != (128, 128) or masks.dtype != np.uint8:
        raise ValueError("expecting square 8-bit alpha measurements")
    if len(masks) > 96:
        return np.concatenate(
            [measure(s, more) for s in np.array_split(masks, (len(masks) + 95) // 96)]
        )
    z = masks.astype(np.float32) / 255
    a = z.sum((1, 2), dtype=np.float64).clip(0.01)
    grid = np.arange(128, dtype=float) + 0.5
    moments = [np.log(a)]
    details, center, radius = [], [], []
    for dim in [1, 2]:
        h = z.sum(dim, dtype=np.float64) / a[:, None]
        mean = h @ grid
        d = grid[None] - mean[:, None]
        rms = np.sqrt((h * d**2).sum(1)).clip(0.5)
        center.append(mean)
        radius.append(rms)
        if more:
            margin = np.cumsum(h, axis=1)
            details.extend([(h * (d / rms[:, None]) ** k).sum(1) for k in [3, 4]])
            details.extend([(margin < t).sum(1) for t in [0.01, 0.10, 0.90, 0.99]])
            details.append((h * h).sum(1))
    # Cross moment of the ink distribution.
    xy = np.einsum("ijk,j,k->i", z, grid, grid, dtype=np.float64) / a
    moments.extend([*center, *radius, (xy - center[0] * center[1]) / (radius[0] * radius[1])])
    moments.extend([shifted(z, a, *t) for t in SHIFTS])
    if more:
        moments.extend([shifted(z, a, *t) for t in MORE])
        moments.extend(details)
    return np.column_stack(moments)


def inputs(x, center, sd):
    return np.c_[np.ones(len(x)), ((x - center) / sd).clip(-4, 4)]


def fit(x, y, has):
    mean, scale = x.mean(0), x.std(0).clip(0.001)
    z = inputs(x, mean, scale)
    scales, coefficients = [], []
    penalty = np.eye(z.shape[1]) * 48
    penalty[0, 0] = 0.01
    for goal, take in zip(y, has, strict=True):
        q = z[take]
        v = (goal[take] - x[take, : len(SCALE)]) / SCALE
        beta = np.linalg.solve(q.T @ q + penalty, q.T @ v)
        coef = beta.T
        noise = np.median(abs(v - q @ beta), axis=0).clip(0.08) * 1.4826
        coefficients.append(coef)
        scales.append(noise)
    m = np.stack(coefficients)
    average = m.mean(0)
    diff = m - average
    cov = np.einsum("fkp,fkq->kpq", diff, diff) / (len(y) - 1)
    # A small independent intercept allows for a new cut outside the sample span.
    eps = np.eye(z.shape[1]) * 0.00025
    eps[0, 0] = 0.038
    return dict(
        mean=mean,
        scale=scale,
        average=average,
        cov=cov + eps[None],
        noise=np.median(scales, axis=0),
    )


def train(root, out):
    cfg = json.loads((root / "family/config.json").read_text())
    from compose_strokes import select

    assert cfg["chars"] == REF + CHARS["train"]
    names = cfg["train"]
    cols = indices(CHARS["train"])
    refs = [matrix(root, k)[: len(REF), ..., 0] for k in FACES["content"]]
    tables = {}
    for anchor, src in enumerate(FACES["content"]):
        group = [n for n in names if select(refs, matrix(root, n)[: len(REF), ..., 0]) == anchor]
        x = measure(matrix(root, src)[cols, ..., 0], True)
        samples = []
        for t in group:
            print(src, t, flush=True)
            samples.append(measure(matrix(root, t)[cols, ..., 0]))
        use = coverage(root, group)[:, cols]
        result = fit(x, samples, use)
        for key, v in result.items():
            tables[str(anchor) + "_" + key] = v
    np.savez_compressed(out, **tables)


class Style:
    def __init__(self, file, key, source, dest, noise=1.0):
        with np.load(file) as d:

            def value(k):
                return d[str(key) + "_" + k]

            self.mean, self.scale = value("mean"), value("scale")
            prior, cov, scatter = value("average"), value("cov"), value("noise")
        x = measure(source, True)
        features = inputs(x, self.mean, self.scale)
        target = (measure(dest) - x[:, : len(SCALE)]) / SCALE
        fits = []
        for beta, sigma, sd, y in zip(prior, cov, scatter, target.T, strict=True):
            residual = y - features @ beta
            design = sigma @ features.T
            gram = features @ design
            variance = (noise * sd) ** 2
            deviation = np.eye(len(features)) * variance
            err = residual - gram @ np.linalg.solve(gram + deviation, residual)
            downweight = np.diag(np.maximum(0.0, abs(err) - 2 * sd) ** 2)
            fits.append(beta + design @ np.linalg.solve(gram + deviation + downweight, residual))
        self.coefs = np.stack(fits, axis=1)

    def predict(self, images):
        x = measure(images, True)
        return x[:, : len(SCALE)] + SCALE * (inputs(x, self.mean, self.scale) @ self.coefs)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    train(a.root, a.out or a.root / "family/optics.npz")
