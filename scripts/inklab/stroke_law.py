"""Episode-trained ridge features for growth of print strokes and their drift."""

import json

import torch
from torch import nn

from stroke_tasks import K, ROLE
from blocks import load_weights


class Scale(nn.Module):
    def __init__(self, hidden=56, width=24, penalty=0.06, blind=False, kind="learn"):
        super().__init__()
        if kind not in ("learn", "constant", "linear"):
            raise ValueError(kind)
        self.kind = kind
        self.blind = blind
        self.penalty = penalty
        self.encoder = nn.Sequential(
            nn.Linear(2 * K, hidden),
            nn.SiLU(),
            nn.Linear(hidden, hidden),
            nn.SiLU(),
            nn.Linear(hidden, width),
            nn.Tanh(),
        )

    def mask(self, x):
        if not self.blind:
            return x
        return torch.cat([x[..., :ROLE], torch.zeros_like(x[..., ROLE:])], -1)

    def phi(self, x, location):
        if self.kind == "constant":
            return torch.ones_like(x[..., :1])
        if self.kind == "linear":
            return x
        return self.encoder(torch.cat([x, x - location], -1))

    def calibrate(self, examples, target, weights=None):
        x = self.mask(examples)
        if weights is None:
            weights = torch.ones_like(target[..., :1])
        w = weights / weights.sum(1, keepdim=True)
        loc = (x * w).sum(1, keepdim=True)
        basis = self.phi(x, loc)
        dim = basis.size(-1)
        prior = torch.eye(dim, device=x.device) * self.penalty
        # Two iteratively reweighted solves; gradients of the downstream
        # prediction flow through both the encoder and the support fit.
        a = w
        for j in range(2):
            u = (basis * a).sum(1, keepdim=True)
            b = (target * a).sum(1, keepdim=True)
            z = basis - u
            rhs = (z * a).transpose(-1, -2)
            beta = torch.linalg.solve(rhs @ z + prior, rhs @ (target - b))
            if j == 0:
                e = z @ beta + b - target
                a = w / torch.sqrt(
                    1.0 + (e[..., :1] / 0.45).square() + 0.28 * (e[..., 1:] / 0.55).square()
                )
                a = a / a.sum(1, keepdim=True)
        return loc, u, b, beta

    def infer(self, sample, rule):
        loc, u, b, beta = rule
        return (self.phi(self.mask(sample), loc) - u) @ beta + b

    def forward(self, support, y, query):
        return self.infer(query, self.calibrate(support, y))


def trained(path):
    cfg = json.loads((path / "config.json").read_text())
    return load_weights(Scale(**cfg["architecture"]), path / "model.safetensors", "cpu")
