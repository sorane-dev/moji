"""Learn how to combine a set of other letters' terminals.

Curves are compared in coordinates of the cross-section at the base of a
tip. The endpoints of each synthesized curve are fixed in that frame.
"""

import torch
from torch import nn

KINDS = ("plain", "single", "sharp", "synth")


def unit(z):
    return z / (1.0 + (z * z).mean(-1, keepdim=True)).sqrt()


class Terminals(nn.Module):
    def __init__(self, kind, d=96, h=32):
        super().__init__()
        self.kind = kind
        self.h = h
        self.encoder = nn.Sequential(nn.Linear(104, d), nn.SiLU(), nn.Linear(d, d), nn.SiLU())
        self.readout = nn.Linear(d, h * 3 + 2)
        self.synthesis = kind == "synth"
        if self.synthesis:
            self.decoder = nn.Sequential(nn.Linear(h * 2 + 82, d), nn.SiLU(), nn.Linear(d, 78))

    def forward(self, x, q, k, mask):
        u = self.readout(self.encoder(x))
        key = u[k]
        source = u[q]
        n = self.h
        d = unit(source[:, :, :n])
        address = unit(key[:, :, n : 2 * n])
        logits = (d @ address.transpose(1, 2)) * (n**-0.5) + key[:, :, 2 * n][:, None]
        logits = logits.masked_fill(~mask, -1e4)
        z = torch.cat([logits, source[:, :, 2 * n + 1 : 2 * n + 2]], dim=2)
        a = torch.softmax(z, 2)
        vote = a[:, :, :-1]
        keep = a[:, :, -1:]
        # Normalized samples inside x are standardised in one common unit.
        current = x[q][:, :, 22:]
        bank = x[k][:, :, 22:]
        result = vote @ bank + keep * current
        if self.synthesis:
            h = torch.cat([unit(source[:, :, -n:]), vote @ unit(key[:, :, -n:]), result], dim=-1)
            correction = self.decoder(h)
            result = result + torch.nn.functional.pad(correction, (2, 2))
        return result, vote, keep


def criterion(v, q, k, t, table, kind):
    pred, vote, keep = v
    target = table[t][:, :, 22:]
    err = pred - target
    point = err.square().mean()
    pair = err.view(*err.shape[:2], -1, 2)
    slope = (pair[:, :, 2:] - pair[:, :, :-2]).square().mean()
    variance = point * 0.0
    if kind in ("single", "sharp"):
        energy = table[:, 22:].square().mean(-1, keepdim=True)
        variance = (vote @ energy[k] + keep * energy[q]).mean() - pred.square().mean()
    return (
        point
        + 0.94 * slope
        + {"plain": 0.0, "single": 1.0, "sharp": 0.36, "synth": 0.0}[kind] * variance
    )
