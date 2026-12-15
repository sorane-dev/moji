"""Decode ordered, native vector spans of a terminal.

The same weights act at every span, with access to its neighbours and to
the whole drawing. Neither identities nor a fixed count of corners appear
in the model. Rendering knots, lines, smooth joins and Bézier curves is
part of the differentiable training graph.
"""

import json
import torch
import numpy as np
from torch import nn
from torch.nn.functional import normalize
from tip_net import Block, initialize
from blocks import load_weights
from tip_arcs import bez


def neighbours(x):
    empty = torch.zeros_like(x[:, :1])
    return torch.cat([torch.cat([empty, x[:, :-1]], 1), x, torch.cat([x[:, 1:], empty], 1)], 2)


class Script(nn.Module):
    def __init__(self, width=80):
        super().__init__()
        self.photo = nn.Sequential(nn.Linear(448, 32), nn.SiLU())
        self.stem = nn.Sequential(
            nn.Linear(16 + 32 + 40 + 12, width), nn.SiLU(), nn.Linear(width, width)
        )
        self.route = nn.Linear(21 * 3, width)
        self.hidden = nn.Sequential(Block(width), Block(width), nn.LayerNorm(width))
        self.head = nn.Linear(width, 6)
        initialize(self.head, 0.002)
        self.register_buffer(
            "scale",
            torch.tensor(
                [
                    110,
                    70,
                    110,
                    70,
                    0.55,
                    0.55,
                    0.35,
                    0.35,
                    1,
                    1,
                    1,
                    1,
                    1,
                    1,
                    25,
                    25,
                    70,
                    165,
                    100,
                    90,
                    135,
                ],
                dtype=torch.float32,
            ),
        )
        self.register_buffer(
            "offset",
            torch.tensor(
                [80, 0, 80, 0, 0, 0, 0.33, 0.33, 0, 0, 0, 0, 0, 0, 6, 6, 70, 165, 0, 0, 0],
                dtype=torch.float32,
            ),
        )

    def forward(self, field, rail):
        y, x, code = torch.split(field, [16, 448, 52], -1)
        context = self.stem(torch.cat([y, self.photo(x), code], -1))
        delta = rail[:, :, 2:4] - rail[:, :, :2]
        desc = torch.cat([rail, delta, torch.linalg.vector_norm(delta, dim=2, keepdim=True)], 2)
        span = ((desc - self.offset) / self.scale).clamp(-5, 5) * rail[:, :, 12:13]
        h = self.route(neighbours(span)) + context[:, None, :]
        return torch.tanh(self.head(self.hidden(h))) * rail[:, :, 12:13]


def restore(folder, device="cpu"):
    config = json.loads((folder / "run.json").read_text())["model"]
    return load_weights(Script(**config), folder / "model.safetensors", device)


def prepend(u, x):
    return torch.cat([u, x[:, :-1]], 1)


def following(x):
    return torch.cat([x[:, 1:], torch.zeros_like(x[:, :1])], 1)


def turn(theta):
    return torch.stack([theta.cos(), theta.sin()], -1)


def mix(initial, y, rate):
    return initial + (y - initial) * rate


def render(rail, f, actions):
    first, last, kind, mask = rail[:, :, 9:13].split(1, -1)
    linear = rail[:, :, 8:9]
    start = f[:, None, 4:6]
    end = f[:, None, 6:8]
    base = rail[:, :1, :2]
    far = -base
    points = rail[:, :, 2:4] + actions[:, :, :2] * (1 - last) * 27.0
    # A straight shoulder must continue the line it meets.
    a = base + start * ((points - base) * start).sum(2, keepdim=True).clamp_min(3)
    b = far + end * ((points - far) * end).sum(2, keepdim=True).clamp_min(3)
    points = mix(points, a, first * linear)
    points = mix(points, b, following(last * linear))
    p = prepend(base, points)
    chord = (points - p) * mask
    size = torch.linalg.vector_norm(chord, dim=2, keepdim=True)
    normal = chord / size.clamp_min(0.01)
    rot = rail[:, :, 4:6] + 0.48 * actions[:, :, 2:4]
    gain = (rail[:, :, 6:8] + 0.25 * actions[:, :, 4:6]).clamp(0.055, 0.96)
    # Rotate relative to the chord, including for a descending curve.
    t = turn(rot)
    nx, ny = normal.split(1, 2)
    tangent = t * nx.unsqueeze(-1) + torch.stack([-t[:, :, :, 1], t[:, :, :, 0]], 3) * ny.unsqueeze(
        -1
    )
    left, right = tangent.unbind(2)
    left = mix(mix(left, start, first), normal, linear)
    right = mix(mix(right, -end, last), normal, linear)
    soft = mask * (1 - last) * (1 - kind.abs())
    smooth = normalize(right + following(left), dim=2, eps=0.0001)
    left = mix(
        left, prepend(torch.zeros_like(base), smooth), prepend(torch.zeros_like(first[:, :1]), soft)
    )
    right = mix(right, smooth, soft)
    handles = mix(gain, 1 / 3, linear) * size
    ctrl = torch.stack(
        [p, p + handles[:, :, :1] * left, points - handles[:, :, 1:] * right, points], 2
    )
    return ctrl, left, right, size


class Sampler:
    """Read equal arc-length samples. Linear interpolation retains gradients."""

    def __init__(self, device, steps=12):
        self.weights = torch.tensor(
            bez(np.arange(1, steps + 1) / steps), device=device, dtype=torch.float32
        )
        self.t = torch.linspace(0, 1, 97, device=device)
        self.steps = steps

    def __call__(self, ctrl, mask):
        body = self.weights @ ctrl
        path = torch.cat([ctrl[:, 0, :1], body.flatten(1, 2)], 1)
        valid = mask.unsqueeze(-1).expand(-1, -1, self.steps).flatten(1)
        length = torch.linalg.vector_norm(path[:, 1:] - path[:, :-1], dim=2) * valid
        s = torch.cat([torch.zeros_like(length[:, :1]), length.cumsum(1)], 1)
        times = s[:, -1:] * self.t
        at = torch.searchsorted(s.detach(), times.detach()).clamp(1, path.shape[1] - 1)
        lo = s.gather(1, at - 1)
        a = path.gather(1, (at - 1).unsqueeze(-1).expand(-1, -1, 2))
        b = path.gather(1, at.unsqueeze(-1).expand(-1, -1, 2))
        x = (times - lo) / (s.gather(1, at) - lo).clamp_min(0.0001)
        return mix(a, b, x.unsqueeze(-1)), s[:, self.steps :: self.steps] * 96 / s[
            :, -1:
        ].clamp_min(0.01)
