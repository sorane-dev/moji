"""Learn which evidence on a reference panel transfers to which new letter.

A common attention rule asks one question per requested character, with the
same parameters for every weight and maker. Both shape likelihoods and
estimated physical attributes are predicted for each answer.
"""

from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F

from blocks import load_weights
from panel_context import read_json

DIM = 26
LABEL = 23
MEASURES = 6


class Panel(nn.Module):
    def __init__(self, width=40, key=12, shared=False, pure=False):
        super().__init__()
        self.width = width
        self.key = key
        self.shared = shared
        self.pure = pure
        self.register_buffer("strength", torch.ones(MEASURES))
        self.obs = nn.Linear(2 * DIM + MEASURES, width)
        self.input = nn.Linear(LABEL, width, bias=False)
        self.refine = nn.Linear(width, width + key)
        self.ask = nn.Linear(LABEL, key)
        self.bias = nn.Linear(LABEL, width)
        self.mix = nn.Linear(width + MEASURES, width)
        self.notify = nn.Linear(width, DIM + 1)
        self.same = nn.Parameter(torch.tensor(0.25))

    def forward(self, delta, distance, reference, target, bank, prior):
        # delta: B,R,D,C. Separate donor d stays in the same slot across
        # all references. A donor is a whole design, never an isolated part.
        x = delta.clamp(-4, 4)
        diff = distance.clamp(0, 5)
        token = torch.cat([x, x.abs() - 0.7, diff - 1], -1)
        h = F.silu(self.obs(token) + self.input(reference)[:, :, None])
        pair = self.refine(h).transpose(1, 2)
        val, key = pair.split([self.width, self.key], -1)
        if self.shared:
            target = torch.zeros_like(target)
        query = self.ask(target)
        qweight = (query[:, None] @ key.transpose(-2, -1)) / (self.key**0.5)
        vote = target[:, :, :3] @ reference[:, :, :3].transpose(-2, -1)
        score = qweight + self.same * vote[:, None]
        attention = score.clamp(-5, 5).softmax(-1)
        aggregate = attention @ torch.cat([val, diff.transpose(1, 2)], -1)
        summary = aggregate.transpose(1, 2)
        hidden = F.silu(self.mix(summary) + self.bias(target)[:, :, None])
        effect = self.notify(hidden)
        # The learned score is a change to the global style metric. With
        # no matching evidence the explicit prior still treats families equally.
        distance0 = (diff * self.strength).sum(-1).mean(1, keepdim=True)
        local = (summary[..., self.width :] * self.strength).sum(-1)
        gain = 4.0 * torch.tanh(effect[..., 0] * 0.25)
        raw = prior[:, None] + gain - 0.42 * distance0 - 0.58 * local
        weight = raw.softmax(-1)
        correction = 2.8 * torch.tanh(effect[..., 1:] / 2.8)
        if self.pure:
            correction = correction * 0.0
        out = ((bank + correction) * weight.unsqueeze(-1)).sum(2)
        return out, weight, attention, correction, gain


def objective(answers, expected):
    estimate, weight, _, offset, gain = answers
    real, topo, appearance = expected
    err = (estimate - real).abs()
    mse = F.smooth_l1_loss(estimate, real, beta=0.75, reduction="none")
    terms = torch.cat(
        [mse[..., 0:1] * 2.25, mse[..., 1:6] * 0.73, mse[..., 6:10] * 0.93, mse[..., 10:] * 0.26],
        -1,
    )
    match = (weight * topo).sum(-1)
    choice = -(0.045 + 0.955 * match).log()
    # Keep a distribution over actual contour exemplars. Penalize placing
    # all its mass on a homogeneous but wrong shape family.
    style = 0.42 * appearance[..., 4] + 0.58 * appearance[..., 5]
    overlap = weight * torch.exp(-2.0 * style.clamp(0, 5.0))
    shape = -0.5 * (0.0005 + overlap.sum(-1)).log()
    ridge = ((offset.square().mean(-1) + 0.17 * gain.square()) * weight.detach()).sum(-1)
    risk = terms.mean() + 0.08 * choice.mean() + 0.32 * shape.mean()
    loss = risk + 0.011 * ridge.mean()
    fields = torch.stack(
        [
            loss,
            err[..., 0].mean(),
            err[..., :10].mean(),
            match.mean(),
            shape.mean(),
            risk,
            1 / weight.square().sum(-1).mean(),
        ]
    )
    return loss, fields.detach()


def load(folder: Path, dev="cpu"):
    cfg = read_json(folder / "config.json")
    model = load_weights(Panel(**cfg["model"]), folder / "model.safetensors", dev)
    return model, cfg
