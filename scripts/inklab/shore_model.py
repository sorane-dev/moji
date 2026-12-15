"""Learning whether two original black islands meet in the new cut."""

import json
import numpy as np
import torch
from torch import nn

from blocks import load_weights
from shore import LOCAL, GLOBAL, ZOOM
from cut_style import S_DIM


def clearance(y, s):
    # A constant brush depends only on the direction of separation.
    # An alternative moves the handles by the two miter displacements.
    r = y[..., 0] * 5.0
    u = y[..., 2:4].square()
    stretch = r * (1.0 + (u * s[:, None, 4:6]).sum(-1) / 64.0)
    shrink = 2.0 * (u * s[:, None, :2]).sum(-1)
    miter = 2.0 * (y[..., -2:] * s[:, None, :2]).sum(-1)
    return stretch - shrink, stretch + miter


class Contact(nn.Module):
    def __init__(self, d=48, blind=False):
        super().__init__()
        self.blind = blind
        self.style = nn.Linear(S_DIM, d)
        self.stroke = nn.Linear(LOCAL + 2, d)
        self.ink = nn.Linear(ZOOM**2, d)
        self.context = nn.Linear(GLOBAL, d)
        self.local = nn.Sequential(nn.SiLU(), nn.Linear(d, d), nn.SiLU(), nn.Linear(d, d))
        self.merge = nn.Sequential(
            nn.LayerNorm(3 * d + 2),
            nn.Linear(3 * d + 2, d),
            nn.SiLU(),
            nn.Linear(d, d),
            nn.SiLU(),
            nn.Linear(d, 1),
        )

    def forward(self, x, y, h, s):
        main = self.style(s)
        free = self.context(x)
        if not self.blind:
            free = free + self.ink(h.flatten(1).float() / 127.5 - 1.0)
        a, b = clearance(y, s)
        signals = torch.cat([y, a[..., None] / 4.0, b[..., None].clamp(-12.0, 12.0) / 4.0], -1)
        z = self.local(self.stroke(signals) + main[:, None, :])
        prior = a.amin(1)
        agg = torch.cat(
            [
                main,
                free,
                z.amax(1),
                prior[:, None] / 3.0,
                b.amin(1, keepdim=True).clamp(-12.0, 12.0) / 4.0,
            ],
            1,
        )
        return self.merge(agg).squeeze(1) + (0.70 - prior)


def restore(folder):
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(Contact(**cfg["model"]), folder / "model.safetensors", "cpu")


@torch.inference_mode()
def contact(net, links, style):
    if not len(links.pair):
        return np.empty(0), np.empty(0)
    x, y, h = (torch.from_numpy(t) for t in links.describe())
    s = torch.tensor(style, dtype=torch.float32)[None].expand(len(x), -1)
    z = net(x, y, h, s)
    prior = 0.70 - clearance(y, s)[0].amin(1)
    return z.numpy().astype(float), prior.numpy().astype(float)
