"""Refine a terminal using the mistakes made on a short practice sheet.

The query can see the first draft and its context. Keys are first drafts
of the same part of the practice letters. Values carry the observed print
and differences in silhouette, both before any cross-stroke adjustment.
"""

import numpy as np
import torch
from blocks import load_weights
from tip_edge_read import FEATURES
from tip_net import Block, initialize
from tip_practice import taper
from torch import nn


def smooth_transfer(m):
    """Project displacements, not the curve itself.

    Limit bending energy of the change and make it expensive to tilt
    either shoulder. No straightness prior on the shape being drawn.
    """
    u = m.basis.astype(np.float64)
    second = np.diff(u.reshape(len(u), 97, 2), n=2, axis=1).reshape(len(u), -1)
    seam = u[:, np.r_[4:12, 182:190]]
    t = np.arange(97)
    q = np.minimum(1.0, np.minimum(t, 96 - t) / 21)
    w = np.repeat(q * q * (3 - 2 * q), 2)
    normal = np.eye(len(u)) + 3.2 * (second @ second.T) + 12 * (seam @ seam.T)
    gain = np.linalg.solve(normal, (u * w) @ u.T).T
    factor = m.scale**0.76
    return gain * factor[:, None] / factor[None, :]


class Glance(nn.Module):
    def __init__(self, m, width=112, heads=4, use_sheet=True, context=True, optical=False):
        super().__init__()
        self.use_sheet = use_sheet
        self.context = context
        self.heads = heads
        self.photo = nn.Sequential(nn.Linear(448, 32), nn.SiLU())
        self.stem = nn.Linear(16 + 32 + 40 + 40 + FEATURES, width)
        if use_sheet:
            self.query = nn.Linear(width, heads * 16)
            self.key = nn.Linear(56, heads * 16)
            self.value = nn.Sequential(nn.Linear(176, 96), nn.SiLU(), nn.Linear(96, heads * 16))
            self.combine = nn.Linear(heads * 16, width)
        self.adjust = nn.Sequential(Block(width), Block(width), nn.LayerNorm(width))
        self.head = nn.Linear(width, 40)
        initialize(self.head, 0.003)
        self.register_buffer(
            "fade",
            torch.tensor(smooth_transfer(m) if optical else taper(m), dtype=torch.float32),
        )

    def memory(self, bank):
        if not self.use_sheet:
            return None
        v, mask = bank
        k = v[:, :, :56]
        keys = self.key(k).unflatten(-1, (self.heads, 16))
        values = self.value(v).unflatten(-1, (self.heads, 16))
        return k, keys, values, mask

    def attend(self, u, locate, role, mem):
        center, key, value, mask = mem
        q = self.query(u).view(len(u), 1, self.heads, 16)
        relative = center[role] - locate[:, None]
        distance = relative.square().sum(2) * 0.095
        sim = (key[role] * q).sum(-1) * 0.25 - distance[:, :, None]
        show = mask[role]
        if self.training:
            # Vary the examples. Keep one if dropout would empty a sparse role.
            active = show & (torch.rand_like(distance) > 0.22)
            show = torch.where(active.any(1, keepdim=True), active, show)
        weights = sim.masked_fill(~show[:, :, None], -1e4).softmax(dim=1)
        read = (weights.unsqueeze(-1) * value[role]).sum(1).flatten(1)
        return self.combine(read)

    def forward(self, field, role, mem):
        core, ink, z, old, silhouette = torch.split(field, [16, 448, 40, 40, FEATURES], 1)
        view = self.photo(ink)
        if not self.context:
            view = torch.zeros_like(view)
        aux = torch.cat([core, view, z, (old - z) * 3, silhouette], 1)
        u = self.stem(aux)
        if self.use_sheet:
            u = u + self.attend(u, torch.cat([core, z], 1), role, mem)
        change = self.head(self.adjust(u))
        return old + 0.32 * (torch.tanh(change) @ self.fade)


def restore(folder, m, device="cpu"):
    import json

    config = json.loads((folder / "run.json").read_text())["model"]
    return load_weights(Glance(m, **config), folder / "model.safetensors", device)


@torch.inference_mode()
def predict(model, m, test, panel, device="cpu", batch=768):
    from cool import pace
    from tip_edge_read import banks, features

    x = features(m, test)
    k = test["kind"]
    mem = model.memory(banks(m, [panel], device))
    parts = []
    for a in range(0, len(k), batch):
        s = slice(a, a + batch)
        field = torch.as_tensor(x[s], device=device)
        roles = torch.as_tensor(k[s], dtype=torch.long, device=device)
        parts.append(model(field, roles, mem).cpu().numpy())
        pace(device)
    return np.vstack(parts)
