"""A shared-ink model. Predict left, right, or *both* for each black pixel.

All examples are rotated to put the axis of composition along x. Two sets
of appearance charts come from other characters with the same component.
They are uncertain guides. The model may keep a pixel on both layers.
"""

from pathlib import Path
import json
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import pack, unpack, Mod, Global, Local, load_weights
from sources import ROOT, hash_of


def lattice(n):
    x = (torch.arange(n) + 0.5) * (128.0 / n)
    a, b = torch.meshgrid(x, x, indexing="ij")
    return torch.stack([b, a], -1)


def mapped(x, grid):
    n, c, h, w = x.shape
    return F.grid_sample(x, grid, mode="bilinear", align_corners=False, padding_mode="zeros")


class Peel(nn.Module):
    def __init__(self, d=40):
        super().__init__()
        self.register_buffer("grid", lattice(32))
        self.embed = nn.Sequential(nn.Linear(17, d * 4), nn.SiLU(), nn.Linear(d * 4, d * 4))
        self.intake = nn.Linear(16 + 2 + 8, d)
        self.local = Mod(d, d * 4)
        self.pool1 = nn.Linear(d * 4, d * 2)
        self.mid = Mod(d * 2, d * 4)
        self.pool2 = nn.Linear(d * 8, d * 4)
        self.deep = nn.ModuleList([Mod(d * 4, d * 4) for _ in range(2)])
        self.join = Global(d * 4)
        self.u2 = nn.Linear(d * 4, d * 8)
        self.upmid = Mod(d * 2, d * 4)
        self.u1 = nn.Linear(d * 2, d * 4)
        self.uplocal = Mod(d, d * 4)
        self.read = nn.Sequential(
            nn.LayerNorm(d), Local(d, d * 2), nn.SiLU(), nn.Linear(d * 2, 16 * 3)
        )

    def forward(self, ink, refs, prior, turned):
        n = len(ink)
        r = refs.float() / 255.0
        signals = F.interpolate(r[:, :, 0], size=(32, 32), mode="bilinear", align_corners=False)
        lo, hi = prior[:, :, :2], prior[:, :, 2:]
        g = (self.grid - lo[:, :, None, None]) / (
            (hi - lo)[:, :, None, None].clamp_min(1.0)
        ) * 2.0 - 1.0
        hints = mapped(r[:, :, 1:].reshape(n * 2, 3, 16, 16), g.flatten(0, 1)).reshape(n, 6, 32, 32)
        exists = (r.amax((-2, -1)) > 0.02).float()
        mask = torch.cat([signals, hints], 1).permute(0, 2, 3, 1)
        info = torch.cat(
            [prior.flatten(1) / 64 - 1.0, turned.float()[:, None], exists.flatten(1)], 1
        )
        cond = self.embed(info)[:, None]
        xy = (self.grid / 64.0 - 1.0)[None].expand(n, -1, -1, -1)
        x = self.intake(torch.cat([pack(ink[:, :, :, None], 4), xy, mask], 3))
        low = self.local(x, cond)
        mid = self.mid(self.pool1(pack(low)), cond)
        high = self.pool2(pack(mid))
        for f in self.deep:
            high = f(high, cond)
        hi2 = self.join(high)
        mid2 = self.upmid(mid + unpack(self.u2(hi2)), cond)
        low2 = self.uplocal(low + unpack(self.u1(mid2)), cond)
        return unpack(self.read(low2), 4)


def loss(pred, alpha):
    # Targets are only observed on the foreground. This makes it possible
    # to preserve the original antialiasing on the exterior of a glyph.
    a, b = alpha.unbind(1)
    ink = torch.maximum(a, b)
    shared = torch.minimum(a, b) > 0.5
    stage = (b > a).long().masked_fill(shared, 2)
    logp = pred.log_softmax(-1).gather(-1, stage[..., None]).squeeze(-1)
    weight = ink.square() * (1.0 + 2.5 * shared.float())
    w = (weight * (-logp) * (1.1 - logp.exp())).sum((1, 2)) / weight.sum((1, 2)).clamp_min(1.0)
    return w.mean()


def data_files(root, name, check=False):
    p = Path(root) / "peel-data" / name
    cfg = json.loads((p / "source.json").read_text())
    if check and (
        cfg["sha"] != hash_of(p / "info.npz") or cfg["images"] != hash_of(p / "parts.npy")
    ):
        raise ValueError("inconsistent evidence")
    with np.load(p / "info.npz") as z:
        table = dict(z)
    return np.load(p / "parts.npy", mmap_mode="r"), table, cfg


def get_model(root=ROOT, device="cpu"):
    p = root / "peel"
    cfg = json.loads((p / "config.json").read_text())
    return load_weights(Peel(cfg["d"]), p / "model.safetensors", device)
