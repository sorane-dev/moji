"""A NumPy implementation of the learned family of outline motions.

A 16-letter reference, or another explicitly supplied subset, is a small
least-squares problem. There is no gradient descent at reproduction time.
All coordinates use 128 units per em. Every stroke can be curved.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import json

import numpy as np

from cut_geometry import cubic, prepare, turn
from cut_port import Net, silu
from print_data import field

KIT = Path(__file__).resolve().parents[2] / "presets" / "ink-lab" / "family"


class Laws(Net):
    def __init__(self, folder=KIT):
        super().__init__(folder / "model.safetensors")
        data = json.loads((folder / "config.json").read_text())
        self.setup = data["model"]
        self.fit = data["fit"]

    def modes(self, item, simple=False):
        base = item["base"]
        x = item["x"]
        geo = item["geo"].astype(np.float16).astype(np.float32)
        links = item["adj"]
        xy = x[:, None, :] / 64.0 - 1.0
        axis = np.broadcast_to(self.weights["eyes"], base.shape)
        rules = np.concatenate([base, axis, xy * axis], axis=1)
        prior = self.weights["axes"] @ rules
        if simple:
            return prior
        affine = self.affine
        h = affine("shape", geo)
        if not self.setup["blind"]:
            pixels = item["view"].astype(np.float32) / 127.5 - 1.0
            h += affine("paper.2", silu(affine("paper.0", pixels)))
        for layer in range(self.setup["layers"]):
            k = f"blocks.{layer}."
            z = self.norm(k + "norm", h)
            near = affine(k + "out", z)[links[:, :4]].reshape(len(z), -1)
            whole = affine(k + "global_proj", z.mean(0, keepdims=True))
            h = h + affine(k + "mix.1", silu(affine(k + "inp", np.c_[z, near]) + whole))
        columns = self.setup["width"]
        v = affine("changes.1", self.norm("changes.0", h)).reshape(len(x), columns, 2)
        return np.concatenate([prior, np.tanh(v) * (1.1 / columns**0.5)], axis=1)

    def reference(self, paths, images, simple=False):
        parts = []
        for p, img in zip(paths, images, strict=True):
            item = prepare(p)
            parts.append(observe(item, self.modes(item, simple), img, self.fit["quad"]))
        return Observations(parts, self.fit)


@lru_cache(maxsize=8)
def nodes(count):
    # Rows correspond to one straight edge or one third of a cubic.
    z, w = np.polynomial.legendre.leggauss(count)
    u = (z + 1.0) * 0.5
    t = (u[None] + np.arange(3)[:, None]) / 3.0
    b, d = cubic(t)
    line = np.stack([1.0 - u, u * 0, u * 0, u], -1)
    slope = np.broadcast_to([-1, 0, 0, 1], line.shape)
    basis = np.concatenate([b, line[None]])
    weights = np.concatenate([d / 3.0, slope[None]]) * (w * 0.5)[:, None]
    return basis, weights


def sample(images, xy, i):
    places = xy - 0.5
    x, y = np.floor(places).astype(np.int32).T
    a, b = (places - np.stack([x, y], axis=-1)).T

    def take(s, t):
        valid = (s >= 0) & (s < 128) & (t >= 0) & (t < 128)
        return np.where(valid, images[i, t.clip(0, 127), s.clip(0, 127)], 0)

    row = (1 - a) * take(x, y) + a * take(x + 1, y)
    other = (1 - a) * take(x, y + 1) + a * take(x + 1, y + 1)
    return ((1 - b) * row + b * other - 128.0) * 0.05


def observe(item, modes, img, q):
    b, d = nodes(q)
    adj, geo, x = item["adj"], item["geo"], item["x"]
    head = np.arange(len(x)) - geo[:, 2].astype(int)
    slot = np.where(geo[:, 1] > 0, 3, geo[:, 2]).astype(int)
    end = adj[:, 3]
    js = np.column_stack([head, adj[head, 1], adj[end, 0], end])
    p = (b[slot] @ x[js]).reshape(-1, 2)
    deriv = (d[slot] @ x[js]).reshape(-1, 2)
    v = turn(deriv) * item["sign"]
    arclength = np.linalg.norm(v, axis=1)
    direction = v / arclength[:, None].clip(1e-5)
    original = np.asarray(img)
    if original.shape != (128, 128) or original.dtype != np.uint8:
        raise ValueError("expected 128 by 128 8-bit coverage")
    src = field(original)[None, ..., 1]
    zero = sample(src, p, 0)
    dark = sample(src, p - direction * 0.68, 0)
    light = sample(src, p + direction * 0.68, 0)
    w = arclength * (dark - light).clip(0.01, 1)
    w = w / max(1.0, w.sum())
    response = (b[slot] @ modes.reshape(len(x), -1)[js]).reshape(len(p), -1, 2)
    return p, response, direction, zero, w


@dataclass
class Design:
    coefficients: np.ndarray
    gram: np.ndarray

    def motion(self, modes):
        return np.einsum("nkj,k->nj", modes, self.coefficients)


class Observations:
    def __init__(self, parts, config):
        if not parts:
            raise ValueError("empty set of reference letters")
        self.count = len(parts)
        self.letter = np.repeat(np.arange(len(parts)), [len(v[0]) for v in parts])
        self.p, self.effect, normal, self.zero, w = [
            np.concatenate(z) for z in zip(*parts, strict=True)
        ]
        self.z = np.einsum("nki,ni->nk", self.effect, normal)
        self.weight = w / self.count
        self.setup = config

    def solve(self, images, *, steps=None, ridge=None, visible=None):
        a = np.asarray(images)
        if a.shape != (self.count, 128, 128) or a.dtype != np.uint8:
            raise ValueError("expected one 128 by 128 reference print per letter")
        if (a.max((1, 2)) < 128).any() or (a.min((1, 2)) >= 128).any():
            raise ValueError("expected ink and paper in every reference")
        targets = np.stack([field(t)[..., 1] for t in a])
        weights = self.weight
        if visible is not None:
            weights = weights * np.asarray(visible, float)[self.letter]
            if weights.sum() < 1e-7:
                raise ValueError("at least one reference is required")
            weights = weights / weights.sum()
        dim = self.z.shape[1]
        theta = np.zeros(dim)
        reg = np.eye(dim) * (ridge or self.setup["ridge"])
        for stage in range(steps or self.setup["steps"]):
            pos = self.p + np.einsum("nkj,k->nj", self.effect, theta)
            error = sample(targets, pos, self.letter) - self.zero
            goal = self.z @ theta + error.clip(-4.5, 4.5)
            radius = 1.85 if stage == 0 else self.setup["radius"]
            scaled = weights / np.sqrt(1.0 + (error / radius) ** 2)
            trans = self.z.T * scaled
            gram = trans @ self.z + reg
            theta = np.linalg.solve(gram, trans @ goal)
        if not np.isfinite(theta).all():
            raise ValueError("non-finite reference fit")
        return Design(theta, gram)
