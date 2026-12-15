"""CPU-only evaluation of the two compact networks in a weight kit.

Use exactly the same outlines, ray samples, reference fit and sparse solver
as in the training repository. No torch, system-font paths, network or
data repository needed. Batch one to allow arbitrary contour lengths.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.special import expit
from safetensors.numpy import load_file

from cut_calibrate import fit, mode_values
from cut_geometry import prepare
from cut_motion import positive_links
from cut_rays import observe as sample_gaps
from cut_space import protect
from cut_style import observe, estimate, miter_motion
from elastic_curves import Form


KIT = Path(__file__).resolve().parents[2] / "presets" / "ink-lab" / "weight"
METHODS = ("body", "safe", "adapt", "fitted", "airref", "meetref")


def silu(x):
    return x * expit(x)


class Net:
    def __init__(self, path):
        self.weights = load_file(str(path))
        if not all(np.isfinite(v).all() and v.dtype == np.float32 for v in self.weights.values()):
            raise ValueError("expected finite fp32 weights")

    def affine(self, name, x):
        return x @ self.weights[name + ".weight"].T + self.weights[name + ".bias"]

    def norm(self, name, x):
        z = x - x.mean(-1, keepdims=True)
        z = z / np.sqrt((z * z).mean(-1, keepdims=True) + 1.0e-5)
        return z * self.weights[name + ".weight"] + self.weights[name + ".bias"]


class Pressure(Net):
    plain = False

    def __call__(self, item, condition, kana):
        x, base, g, v, links = (item[k] for k in ("x", "base", "geo", "view", "adj"))
        s = np.asarray(condition, np.float32)
        seed = (s[:2, None] * base).sum(1) + s[2:4] + (x / 64.0 - 1.0) * s[4:6]
        gain = np.minimum(4.0, (np.abs(s[:2]).mean() + abs(s[6])) * 0.5)
        a = self.affine
        style = a("style.0", np.r_[s, np.float32(kana)][None])
        amplitude, bias = np.split(a("style.2", silu(style)), 2, axis=-1)
        h = a("geom", np.c_[g, seed * 0.4])
        if not self.plain:
            h += a("ink.2", silu(a("ink.0", v.astype(np.float32) / 127.5 - 1.0)))
        h = h * (1.0 + amplitude) + bias
        for layer in range(3):
            k = f"blocks.{layer}."
            z = self.norm(k + "norm", h)
            partners = a(k + "out", z)[links[:, :4]].reshape(len(z), -1)
            whole = a(k + "global_proj", z.mean(0, keepdims=True))
            h = h + a(k + "mix.1", silu(a(k + "inp", np.c_[z, partners]) + whole))
        z = self.norm("output.0", h)
        change = 2.5 * np.tanh(0.4 * a("output.3", silu(a("output.1", z))))
        return np.c_[seed + change * gain, z].astype(float)


class Opening(Net):
    def logits(self, z, view, condition, kana):
        s = np.broadcast_to(np.asarray(condition, np.float32), (len(z), 16))
        u = np.square(z[:, 1:3])
        scale = (s[:, 4:6] * u).sum(1) / 64.0
        ref = z[:, 0] * (1.0 + scale) - 2.0 * (s[:, :2] * u).sum(1)
        f = np.c_[z[:, 0] / 6.0 - 1.0, z[:, 1:], s, ref / 4.0, np.full(len(z), kana, np.float32)]
        a = self.affine
        h = a("structure", f) + a("ink", view.astype(np.float32) / 127.5 - 1.0)
        for layer in range(3):
            k = f"net.{layer}.net."
            h = h + a(k + "3", silu(a(k + "1", self.norm(k + "0", h))))
        y = a("net.6", silu(a("net.4", self.norm("net.3", h))))
        return ref + y[:, 0], y[:, 1] + (ref - 1.0) * 0.8

    def predict(self, info, white, condition, kana):
        if not white.any():
            return np.zeros(0), np.zeros(0)
        z, view, _, _ = sample_gaps(info, np.flatnonzero(white))
        d, q = self.logits(z, view, condition, kana)
        return d.astype(float), expit(q).astype(float)


@dataclass
class Rule:
    condition: np.ndarray
    beta: np.ndarray
    kana: bool
    letters: str

    def __post_init__(self):
        self.condition = np.asarray(self.condition, np.float32)
        self.beta = np.asarray(self.beta, float)
        if (
            self.condition.shape != (16,)
            or self.beta.shape != (134,)
            or not np.isfinite(self.condition).all()
            or not np.isfinite(self.beta).all()
        ):
            raise ValueError("invalid pressure profile")

    def serialize(self):
        return dict(
            condition=self.condition.tolist(),
            beta=self.beta.tolist(),
            kana=bool(self.kana),
            letters=self.letters,
        )


class Stylist:
    def __init__(self, folder=KIT):
        self.model = Pressure(folder / "pressure.safetensors")
        self.gaps = Opening(folder / "opening.safetensors")

    def learn(self, letters, paths, regular, target, kana):
        if not len(letters) or len(set(letters)) != len(letters):
            raise ValueError("empty or repeated support letter")
        for images in (regular, target):
            if any(
                v.shape != (128, 128) or v.dtype != np.uint8 or v.max() < 128 or v.min() >= 128
                for v in images
            ):
                raise ValueError("expected prints with black and white in a 128-unit square")
        forms = [Form(p) for p in paths]
        if len(forms) != len(letters):
            raise ValueError("wrong reference count")
        items = [prepare(f.paths) for f in forms]
        rows = [observe(f, a, b) for f, a, b in zip(forms, regular, target, strict=True)]
        if any(r[2][2] < 1.0e-4 for r in rows):
            raise ValueError("no visible edge on a reference")
        s = estimate(rows)
        h = [self.model(i, s, kana) for i in items]
        return Rule(s, fit(forms, items, target, h, s, "adapt"), kana, letters)

    def apply(self, item, rule, methods=METHODS):
        if not set(methods) <= set(METHODS):
            raise ValueError("unknown drawing mode")
        s = rule.condition
        x = item["x"].astype(float)
        j = item["adj"][:, 1]
        out = {}
        if "body" in methods:
            out["body"] = positive_links(x, j, miter_motion(item["base"], x, s, "body"))
        if set(methods) - {"body"}:
            # Match the feature cache used for queries in cut_data.
            # Reference calibration uses the unrounded observations.
            item = dict(item, geo=item["geo"].astype(np.float16).astype(np.float32))
            h = self.model(item, s, rule.kana)
            if "safe" in methods:
                out["safe"] = positive_links(x, j, h[:, :2])
            if set(methods) - {"body", "safe"}:
                initial, basis, _ = mode_values(item, h, s, "adapt")
                adjusted = initial + np.einsum("ndx,d->nx", basis, rule.beta)
                step = positive_links(x, j, adjusted)
                if "adapt" in methods:
                    out["adapt"] = step
                for name in ("fitted", "airref", "meetref"):
                    if name in methods:
                        out[name] = protect(
                            item, step, name, self.gaps, s, rule.kana, predict=Opening.predict
                        )
        for step in out.values():
            if not np.isfinite(step).all() or np.abs(step).max() > 96:
                raise ValueError("invalid displacement")
        return out
