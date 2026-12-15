"""Learn a writing hand's changes of direction from its on-curve points.

The same 16 demonstrations are used throughout. Only their statistics
are used as context at deployment. The decoder sees a free generated arc
and these summaries, never the original terminal at the test opening.
"""

import torch
from torch import nn

from blocks import load_weights

SAMPLES = 97
WINDOWS = (1, 2, 4, 7, 12)


def measurements(path, feat, role, hand):
    """Convert generated paths to local features, including broad turns."""
    x = path
    n = x.shape[0]
    pos = torch.arange(SAMPLES, dtype=torch.long, device=x.device)
    t = pos.float() / 48.0 - 1.0
    one = torch.eye(4, device=x.device)[role]
    step = (x[:, 1:] - x[:, :-1]).norm(dim=2).mean(1).clamp(min=0.1)
    scalar = torch.cat(
        [one, feat[:, 2:3] / 180.0, feat[:, 3:4] / 60.0, feat[:, [5, 7]], step[:, None] / 5.0], 1
    )
    values = [
        x / 150.0,
        t[None, :, None].expand(n, -1, -1),
        scalar[:, None, :].expand(-1, SAMPLES, -1),
        hand,
    ]
    for w in WINDOWS:
        a = (pos - w).clamp(min=0)
        b = (pos + w).clamp(max=SAMPLES - 1)
        left = x - x.index_select(1, a)
        right = x.index_select(1, b) - x
        u = left / (step[:, None, None] * (pos - a).clamp(min=1)[None, :, None])
        v = right / (step[:, None, None] * (b - pos).clamp(min=1)[None, :, None])
        values.extend(
            [
                u,
                v,
                (u[:, :, :1] * v[:, :, 1:] - u[:, :, 1:] * v[:, :, :1]),
                (u * v).sum(-1, keepdim=True),
            ]
        )
    return torch.cat(values, -1), step


class Finish(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Linear(46, 96),
            nn.SiLU(),
            nn.Linear(96, 96),
            nn.SiLU(),
            nn.Linear(96, 64),
            nn.SiLU(),
            nn.Linear(64, 16),
        )

    def forward(self, path, feat, role, hand):
        key, step = measurements(path, feat, role, hand)
        return self.layers(key), step


def restore(root, model, device="cpu"):
    folder = root / "nibs" / model
    return load_weights(Finish(), folder / "model.safetensors", device)
