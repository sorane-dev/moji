"""A reference panel to a continuous conditioning vector, without book IDs.

Training can use arbitrary pages and crops from the same volume but the
target character is never part of the reference set for the episode.
"""

from pathlib import Path

import numpy as np
import torch
from torch import nn

from blocks import load_weights
from folio_data import read
from kuzu import Scribe


class Panel(nn.Module):
    def __init__(self, num, hidden, width):
        super().__init__()
        self.cue = nn.Sequential(nn.Linear(num, hidden), nn.SiLU(), nn.Linear(hidden, hidden))
        self.head = nn.Sequential(
            nn.Linear(2 * (num + hidden) + 1, width),
            nn.LayerNorm(width),
            nn.SiLU(),
            nn.Linear(width, width),
            nn.SiLU(),
            nn.Linear(width, width),
        )
        self.norm = nn.LayerNorm(width)
        self.num = num

    def forward(self, x, n=None):
        # Keep both a mean and dispersion. A dip in mean ink coverage can
        # indicate uniformly light strokes or a few unusually sparse cuts.
        raw = x.clamp(-4, 4)
        z = torch.cat([raw, self.cue(raw)], -1)
        if n is None:
            n = torch.full((len(x), 1), x.size(1), dtype=torch.float, device=x.device)
        mask = (torch.arange(x.size(1), device=x.device)[None, :] < n).float()
        w = mask[:, :, None] / n[:, :, None]
        loc = (w * z).sum(1)
        spread = (w * (z - loc[:, None]).square()).sum(1).add(0.02).sqrt()
        # As the sample size grows the average is less affected by unrelated
        # variation between the letters of the panel.
        a = self.head(torch.cat([loc, spread, (n / 16.0).sqrt()], 1))
        return 0.98 * self.norm(a) * ((n + 0.35) / (n + 2.0)) ** 0.5


class ReferenceNet(nn.Module):
    def __init__(self, classes, books, d, inputs, hidden):
        super().__init__()
        self.flow = Scribe(classes, books, d, planned=True)
        self.adapter = Panel(inputs, hidden, d * 4)


def restore(folder, device="cpu"):
    folder = Path(folder)
    cfg = read(folder / "config.json")
    return load_weights(ReferenceNet(**cfg["network"]), folder / "model.safetensors", device)


@torch.inference_mode()
def condition(net, cue):
    f = np.concatenate([cue.residual, cue.axes], axis=-1)
    x = torch.as_tensor(f, dtype=torch.float32, device=next(net.parameters()).device)
    return net.adapter(x).cpu().numpy()
