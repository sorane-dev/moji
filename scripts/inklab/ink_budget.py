"""A typeface-conditioned prior for optical blackness, independent of image loss.

Fit log area ratios against directional ink and white runs in two content
faces. Treat the fitted regression coefficients as a population of styles.
Condition its empirical Gaussian on the artist's measured reference areas.
"""

import argparse
from pathlib import Path
import numpy as np

from print_data import KREF, KTRAIN, REF, CHARS, indices, matrix
from sources import FACES, ROOT


def mass(a):
    return a.sum((-2, -1), dtype=np.float64) / 255.0


def describe(bases, kana):
    # bases [N, 2, 128, 128, 2]. Ink loss under translation counts projected
    # boundary length at one pixel and responds to voids on longer baselines.
    im = bases[..., 0].astype("float32") / 255
    black = np.maximum(0.5, im.sum((-2, -1)))
    x = [np.log(black[:, 0]), np.log(black[:, 1] / black[:, 0])]
    for direction in [2, 3]:
        for r in [1, 3, 6, 10, 18]:
            u = np.roll(im, r, direction)
            if direction == 2:
                u[:, :, :r, :] = 0.0
            else:
                u[:, :, :, :r] = 0.0
            lost = np.maximum(0.0, im - u).sum((-2, -1)) / black
            x.extend([lost[:, 0], lost[:, 1]])
    x.extend([(np.max(im, axis=i) > 0.15).sum(-1)[:, k] / 128 for i in [2, 3] for k in [0, 1]])
    d = np.abs(im[:, 0] - im[:, 1]).sum((1, 2)) / (black.sum(1))
    x.extend([d, np.sqrt(black[:, 0] / 16384.0)])
    return (
        np.stack(x, 1).astype("float64"),
        black[:, 0].astype("float64"),
        np.asarray(kana, "float64"),
    )


def encode(x, kana, center, sd):
    z = ((x - center) / sd).clip(-5.0, 5.0)
    a = np.c_[np.ones(len(z)), z]
    return np.c_[a, a * kana[:, None]]


def train(root):
    text = CHARS["train"] + KTRAIN
    idx = indices(text)
    flags = np.array([ord(c) < 0x3400 for c in text])
    output = root / "ink-budget"
    output.mkdir(exist_ok=True)
    keep = [matrix(root, n) for n in FACES["content"]]
    stats = []
    for i in range(0, len(idx), 180):
        j = idx[i : i + 180]
        stats.append(describe(np.stack([a[j] for a in keep], 1), flags[i : i + 180]))
    x, black, is_kana = map(np.concatenate, zip(*stats))
    center, sd = x.mean(0), x.std(0).clip(0.0001, None)
    design = encode(x, is_kana, center, sd)
    prior = np.identity(design.shape[1]) * 20.0
    prior[0, 0] = 0.01
    prior[prior.shape[0] // 2, prior.shape[0] // 2] = 2.0
    fits = []
    errors = []
    for name in FACES["train"]:
        y = mass(matrix(root, name)[idx, ..., 0])
        valid = y > 0
        target = np.log(y[valid] / black[valid])
        a = design[valid]
        beta = np.linalg.solve(a.T @ a + prior, a.T @ target)
        loss = target - a @ beta
        fits.append(beta)
        errors.append([np.median(abs(loss[flags[valid] == b])) * 1.4826 for b in (False, True)])
    mean = np.mean(fits, 0)
    covariance = np.cov(np.stack(fits).T)
    noise = np.median(errors, 0).clip(0.014, 0.15)
    np.savez(output / "prior.npz", center=center, sd=sd, mean=mean, cov=covariance, noise=noise)
    print("training letters", len(text), "cuts", len(fits), "residual", noise, flush=True)


class Budget:
    def __init__(self, root, bases, refs, noise=1.0):
        with np.load(root / "ink-budget/prior.npz") as f:
            self.center, self.sd = f["center"], f["sd"]
            mean, cov = f["mean"], f["cov"]
            scales = f["noise"]
        if len(refs) not in (len(REF), len(REF + KREF)):
            raise ValueError("unexpected reference count")
        script = np.arange(len(refs)) >= len(REF)
        features, area, b = describe(bases, script)
        design = encode(features, b, self.center, self.sd)
        y = mass(refs[..., 0])
        self.ratio = y.sum() / area.sum()
        self.has_kana = len(refs) > len(REF)
        residual = np.log(np.maximum(0.5, y) / area) - design @ mean
        v = cov @ design.T
        variance = (scales[script.astype(int)] * noise) ** 2
        # Downweight known outliers once, without seeing any target query.
        coupling = design @ v
        response = np.linalg.solve(coupling + np.diag(variance), residual)
        err = residual - coupling @ response
        diag = variance + np.maximum(0, abs(err) - 2.2 * np.sqrt(variance)) ** 2
        self.beta = mean + v @ np.linalg.solve(coupling + np.diag(diag), residual)

    def estimate(self, bases, kana):
        features, area, b = describe(bases, kana)
        design = encode(features, b, self.center, self.sd)
        y = area * np.exp((design @ self.beta).clip(-1.7, 0.92))
        return y, area * self.ratio

    def choose(self, bases, kana):
        estimate, scaled = self.estimate(bases, kana)
        if not self.has_kana:
            estimate = np.where(np.asarray(kana, dtype=bool), scaled, estimate)
        return estimate, scaled


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    train(**vars(p.parse_args()))
