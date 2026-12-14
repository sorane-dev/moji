"""Conditional flow matching for print from gestures.

The deterministic nib is a useful estimator of average coverage. At
ambiguous bends one can instead transport noise into a complete image,
conditional on exactly the same anonymous pen positions and style axes.
"""

import math
import json
import numpy as np
import torch
from torch import nn

from blocks import Time, pack, unpack, load_weights
from cool import pace
from nib import Nib, sample_features
from trace_fit import batch_lines

CENTER = 0.21
SCALE = 0.365


def representation(ink, sdf):
    return (0.58 * ink + 0.42 * (0.5 + 0.22 * sdf).clamp(0.0, 1.0) - CENTER) / SCALE


def decoded(data):
    return ((data * SCALE + CENTER - 0.5) * 1.5 + 0.5).clamp(0.0, 1.0)


class Brush(Nib):
    def __init__(self, d=64):
        super().__init__(d)
        self.time = Time(d * 2)
        self.noise = nn.Linear(16, d)
        self.focus = nn.Linear(d * 2, d * 2)
        self.skip = nn.Linear(16, d)
        self.mixture = nn.Sequential(nn.Linear(2 * d, d), nn.SiLU(), nn.Linear(d, 16))

    def transfer(self, nib):
        # Import the pen features and spatial context, not the field regressor.
        state = {k: v for k, v in nib.state_dict().items() if not k.startswith("out.")}
        self.load_state_dict(state, strict=False)
        with torch.no_grad():
            self.noise.weight.mul_(0.27)
            self.time.net[-1].weight.mul_(0.27)
            self.focus.weight.mul_(0.27)

    def forward(self, signal, condition, x, t):
        cut, heft, mode = condition.unbind(-1)
        style = self.style(torch.stack([cut * 2 - 1, heft, cut * heft, heft.square(), mode], -1))
        moment = self.time(t)
        z = (style + moment)[:, None]
        current = pack(x[..., None], 4)
        p = self.encode(self.first(pack(signal)) + self.noise(current), z)
        q = self.low(self.down1(pack(p)), z)
        a = self.neck(self.down2(pack(q)), z)
        a = self.mid(self.context(a), z)
        a = self.high(self.merge1(torch.cat([unpack(self.up1(a)), q], -1)), z)
        a = self.decode(self.merge2(torch.cat([unpack(self.up2(a)), p], -1)), z)
        channel = self.focus(moment)[:, None, None]
        small = self.mixture(torch.cat([self.skip(current), a], -1) + channel)
        return unpack(self.out(a) + small, 4)[..., 0]


def load_brush(root, device="cpu", version="brush"):
    folder = root / version
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(Brush(cfg["d"]), folder / "model.safetensors", device)


def loss(net, features, condition, ink, sdf):
    n = len(ink)
    x = representation(ink, sdf)
    noise = torch.randn_like(x)
    t = (torch.arange(n, device=x.device) + torch.rand(n, device=x.device)) / n
    a = (math.pi / 2) * t[:, None, None]
    s, c = a.sin(), a.cos()
    observed = noise * c + x * s
    target = x * c - noise * s
    v = net(features, condition, observed, t)
    estimated = s * observed + c * v
    balance = (estimated.mean((1, 2)) - x.mean((1, 2))).abs().mean()
    edge = (estimated - x).abs() * (1.0 - sdf.abs() / 5).clamp_min(0.0)
    return (v - target).square().mean() + 0.10 * edge.mean() + 0.18 * balance


def initial(seeds, device):
    return torch.stack(
        [
            torch.randn(128, 128, generator=torch.Generator().manual_seed(int(seed)))
            for seed in seeds
        ]
    ).to(device)


@torch.inference_mode()
def solve(net, signal, condition, seeds, steps, midpoint=True):
    """Second order explicit ODE, with angular steps exact for pure rotation."""
    device = next(net.parameters()).device
    x = initial(seeds, device)
    n = len(x)
    dt = math.pi / (2 * steps)
    co = math.cos(0.5 * dt)
    si = math.sin(0.5 * dt)
    for j in range(steps):
        t = torch.full((n,), j / steps, device=device)
        v = net(signal, condition, x, t)
        if j + 1 == steps or not midpoint:
            x = x * math.cos(dt) + v * math.sin(dt)
        else:
            w = net(signal, condition, x * co + v * si, t + 0.5 / steps)
            x = x + 2.0 * si * w
        pace(device)
    return decoded(x).cpu().numpy()


@torch.inference_mode()
def render(net, lines, settings, mode, seeds, steps=14, batch=18, midpoint=True):
    device = next(net.parameters()).device
    if not 1 <= steps <= 40:
        raise ValueError("生成回数が範囲外です")
    if len(seeds) != len(lines):
        raise ValueError("各候補に開始番号を指定してください")
    outputs = []
    for j in range(0, len(lines), batch):
        z = lines[j : j + batch]
        p, mask = (v.to(device) for v in batch_lines(z))
        flags = sample_features(p, mask)
        variants = []
        for family, weight in settings:
            condition = torch.tensor([[family, weight, mode]], device=device, dtype=p.dtype).expand(
                len(z), -1
            )
            variants.append(solve(net, flags, condition, seeds[j : j + batch], steps, midpoint))
        outputs.append(np.stack(variants, 1))
    return np.rint(255 * np.concatenate(outputs)).astype("uint8")
