"""A probabilistic kana press. Content is a codepoint, style is observable.

The only information from a new style is a vector of predicted measurements
at each letter. A shared trainable code per character absorbs its structure.
There is no source glyph or stroke input at synthesis.
"""

from functools import lru_cache
import math
import json

import numpy as np
import torch
from torch import nn

from blocks import load_weights
from cool import pace
from kana_data import index, SEQUENCE, properties
from kana_rules import TypeRules
from kuzu import Scribe
from sources import ROOT, hash_of

BIAS = 0.147
SCALE = 0.323


class KanaPress(Scribe):
    def __init__(self, d=56):
        super().__init__(len(SEQUENCE), 1, d, planned=True)
        self.emb = nn.Parameter(torch.zeros(len(SEQUENCE), 32, 32))
        self.design = nn.Sequential(nn.Linear(27, d * 3), nn.SiLU(), nn.Linear(d * 3, 4 * d))
        self.register_buffer("mean", torch.zeros(len(SEQUENCE), 26))
        self.register_buffer("scale", torch.ones(len(SEQUENCE), 26))

    def condition(self, y, values, keep):
        z = ((values - self.mean[y]) / self.scale[y]).clamp(-3.8, 3.8)
        state = self.design(torch.cat((z * keep, keep), -1))
        return self.code(y + 1) + 2.25 * state

    def forward(self, image, t, y, style):
        return super().forward(
            image, t, (y + 1)[:, None], torch.zeros_like(y), self.emb[y], style[:, None]
        )

    @torch.no_grad()
    def start(self, rules, mean):
        # Empirical 32-square initial values. This parameter remains trainable,
        # and is independent of all glyphs in the held-out fonts.
        self.emb.copy_(torch.as_tensor(mean))
        self.mean.copy_(torch.as_tensor(rules.mean))
        self.scale.copy_(torch.as_tensor(rules.scale))


def image_field(data):
    ink = data[..., 0].float() / 255
    sdf = (data[..., 1].float() - 128) * 0.05
    clean = (ink * 0.62 + 0.38 * (0.5 + 0.235 * sdf).clamp(0.0, 1.0) - BIAS) / SCALE
    return ink, sdf, clean


def density(x):
    return ((x * SCALE + BIAS - 0.5) * 1.45 + 0.5).clamp(0.0, 1.0)


def objective(net, data, y, values, drop=True, rng=None):
    ink, sdf, x = image_field(data)
    device = x.device
    n = len(ink)

    def rand(*shape):
        return torch.rand(*shape, device=device, generator=rng)

    def noise(arr):
        return torch.randn(arr.shape, device=device, generator=rng)

    keep = torch.ones((n, 1), device=device)
    if drop:
        keep = (rand(n, 1) > 0.14).float()
        values = values + 0.091 * noise(values) * net.scale[y]
    code = net.condition(y, values, keep)
    t = (torch.arange(n, device=device) + rand(n)) / n
    angle = t[:, None, None] * (math.pi * 0.5)
    s, c = angle.sin(), angle.cos()
    z = noise(ink)
    observed = x * s + z * c
    v = net(observed, t, y, code)
    target = x * c - z * s
    # Use the clean estimate for edge and total-ink terms, not noisy input.
    error = c * (v - target)
    edge = error.abs() * (1 - sdf.abs() * 0.25).clamp(min=0)
    mass = error.mean((1, 2)).abs()
    return (v - target).square().mean() + 0.14 * edge.mean() + 0.15 * mass.mean()


def normal_noise(seeds, device):
    return torch.stack(
        [torch.randn(128, 128, generator=torch.Generator().manual_seed(int(s))) for s in seeds]
    ).to(device)


@torch.inference_mode()
def solve(net, y, features, seeds, steps=18, guidance=1.24, prior=None, consistency=0.0):
    device = next(net.parameters()).device
    x = normal_noise(seeds, device)
    y = torch.as_tensor(y, dtype=torch.long, device=device)
    feats = torch.as_tensor(features, dtype=torch.float32, device=device)
    n = len(x)
    assert y.shape == (n,) and feats.shape == (n, 26)
    conditional = net.condition(y, feats, x.new_ones((n, 1)))
    if guidance != 1.0:
        neutral = net.condition(y, feats, x.new_zeros((n, 1)))
        ids = torch.cat((y, y))
        pair = torch.cat((conditional, neutral))
    if consistency:
        if prior is None or np.shape(prior) != (n, 32, 32):
            raise ValueError("かなの位置推定を確認してください")
        anchor = (torch.as_tensor(prior, dtype=x.dtype, device=device) - BIAS) / SCALE

    def fn(z, t):
        time = z.new_full((n,), t)
        if guidance == 1.0:
            v = net(z, time, y, conditional)
        else:
            a, b = net(torch.cat((z, z)), time.repeat(2), ids, pair).chunk(2)
            v = b + (a - b) * guidance
        if consistency:
            sn, cs = math.sin(t * math.pi / 2), math.cos(t * math.pi / 2)
            estimate = (sn * z + cs * v).reshape(n, 32, 4, 32, 4).mean((2, 4))
            update = torch.nn.functional.interpolate(
                (anchor - estimate)[:, None], scale_factor=4, mode="bilinear", align_corners=False
            )[:, 0]
            v = v + (consistency * cs / (0.095 + cs * cs)) * update
        return v

    # Midpoint with trig coefficients is exact for an ideal unit rotation.
    dt = math.pi / (2 * steps)
    c, s = math.cos(0.5 * dt), math.sin(0.5 * dt)
    for j in range(steps):
        t = j / steps
        v = fn(x, t)
        if j + 1 == steps:
            x = x * math.cos(dt) + v * math.sin(dt)
        else:
            x = x + 2 * s * fn(c * x + s * v, t + 0.5 / steps)
        pace(device)
    return torch.round(density(x) * 255.0).to(torch.uint8).cpu().numpy()


class Printer:
    def __init__(self, root=ROOT, device="cpu"):
        self.root = root
        self.prior = None
        folder = root / "kana-flow"
        cfg = json.loads((folder / "config.json").read_text())
        self.net = load_weights(KanaPress(cfg["d"]), folder / "model.safetensors", device)
        self.rules = TypeRules.load(root)
        self.orders = json.loads((root / "kana/design.json").read_text())["orders"]
        self.device = device
        self.source = hash_of(folder / "model.safetensors")
        if cfg["rules"] != hash_of(root / "kana/rules.npz") or cfg["sequence"] != SEQUENCE:
            raise ValueError("学習時の文字表と計測条件を確認してください")

    def plan(self, chars, source=None, letters=""):
        if not chars or any(c not in SEQUENCE for c in chars + letters):
            raise ValueError("基本のかなと見本用の漢字を指定してください")
        if any(c in letters for c in chars):
            raise ValueError("作る文字と手本は別々の字を指定してください")
        y = index(chars)
        if source is None:
            return self.rules.mean[y], self.rules.scale[y]
        if len(letters) != len(source) or not letters:
            raise ValueError("見本の数を確認してください")
        return self.rules.estimate(properties(source), letters, chars)

    def generate(
        self, chars, values, seeds, steps=18, guide=1.24, batch=16, consistency=0.0, only_mean=False
    ):
        if not 3 <= steps <= 60 or not 0 <= guide <= 3:
            raise ValueError("段数か誘導の指定を確認してください")
        if (
            len(chars) != len(seeds)
            or np.shape(values) != (len(chars), 26)
            or not np.isfinite(values).all()
        ):
            raise ValueError("設定の数値を確認してください")
        y = index(chars)
        prior = None
        if consistency:
            if not 0 <= consistency <= 2.0:
                raise ValueError("かなの位置の制約は 0 から 2 までです")
            if self.prior is None:
                from kana_prior import Prior

                self.prior = Prior(self.root, self.rules)
            prior = self.prior(chars, values, only_mean)
        return np.concatenate(
            [
                solve(
                    self.net,
                    y[p : p + batch],
                    values[p : p + batch],
                    seeds[p : p + batch],
                    steps,
                    guide,
                    prior[p : p + batch] if consistency else None,
                    consistency,
                )
                for p in range(0, len(chars), batch)
            ]
        )


@lru_cache(maxsize=2)
def _load(root, device, version):
    return Printer(root, device)


def load(root, device="cpu"):
    return _load(root, device, (root / "kana-flow/model.safetensors").stat().st_mtime_ns)
