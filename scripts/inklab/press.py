"""A conditioned distance field around two reference cuts of the same glyph.

The flow branch can shift ink. The other branch can create/delete ink and
change components or counters; it is not tied to either outline's topology.
"""

import json
from pathlib import Path

import numpy as np
import torch
from cool import pace
from torch import nn
from torch.nn import functional as F

from blocks import Global, Local, Mod, pack, unpack, load_weights


def widths(a):
    binary = (a >= 0.5).astype("int16")
    cut = np.diff(np.pad(binary, ((0, 0), (0, 0), (1, 1))), axis=2)
    lengths = np.nonzero(cut < 0)[2] - np.nonzero(cut > 0)[2]
    hist = np.bincount(np.minimum(lengths, 24), minlength=25)
    return np.r_[np.sqrt(hist[1:] / max(1, hist.sum())), hist.sum() / len(binary) / 256]


def traits(refs):
    """Features on known, aligned reference letters only. No font name."""
    a = refs[..., 0].astype("float32") / 255
    n, h, w = a.shape
    xx = (np.arange(w) + 0.5) / w

    def shape(v):
        m = (v * xx).sum(1) / v.sum(1)
        s = ((v * (xx - m[:, None]) ** 2).sum(1) / v.sum(1)) ** 0.5
        return np.stack((m, s), 1)

    axes = np.stack((a.mean(1), a.mean(2)), 0)
    proj = axes.reshape(2, n, 16, 8).mean(-1)
    coarse = a.reshape(n, 8, 16, 8, 16).mean((2, 4))
    # Local 2-point functions sample thickness, clearances and the effect of direction.
    stats = []
    for dy, dx in [(1, 0), (0, 1), (1, 1), (1, -1)]:
        for r in range(1, 14):
            b = np.roll(a, (r * dy, r * dx), (1, 2))
            stats.append((a * b).sum() / a.sum())
    stem_h = np.median(a[0, :, 30:90].sum(0))
    stem_v = np.median(a[2, 35:83, 74:122].sum(-1))
    details = np.stack((a.mean((1, 2)), *shape(axes[0]).T, *shape(axes[1]).T), 1)
    return [
        np.r_[stem_h, stem_v, np.log(max(0.3, stem_v) / max(0.3, stem_h))],
        np.r_[widths(a), widths(a.transpose(0, 2, 1))],
        np.array(stats),
        details.flatten(),
        proj.flatten(),
        coarse.flatten(),
    ]


def features(refs):
    weights = [1.5, 1.25, 2.0, 0.87, 0.8, 0.75]
    return np.concatenate([x * weight for x, weight in zip(traits(refs), weights)]).astype(
        "float32"
    )


class Space:
    """Low dimensional joint reference space. PCA fitted to training faces only."""

    def __init__(self, mean, transform):
        self.mean = mean
        self.transform = transform

    @classmethod
    def fit(cls, refs, rank=20):
        groups = list(zip(*(traits(r) for r in refs)))
        multipliers = [1.5, 1.25, 2.0, 0.87, 0.8, 0.75]
        x = np.array([features(r) for r in refs], dtype=np.float64)
        mean = x.mean(0)
        weights = []
        for w, g in zip(multipliers, groups):
            g = np.array(g)
            scale = np.maximum(np.std(g, axis=0), np.std(g, axis=0).mean() * 0.24)
            weights.append(1 / (np.clip(scale, 1e-6, None) * np.sqrt(g.shape[1])))
        weights = np.concatenate(weights)
        _, s, v = np.linalg.svd((x - mean) * weights, full_matrices=False)
        # Soft whitening preserves the stronger traits and bounds rare directions.
        basis = v[:rank].T * (np.sqrt(len(x)) / np.maximum(s[:rank], s[0] * 0.105))
        return cls(mean.astype("float32"), (weights[:, None] * basis).astype("float32"))

    def encode(self, refs):
        return np.clip((features(refs) - self.mean) @ self.transform, -2.9, 2.9).astype("float32")

    def save(self, path):
        np.savez(path, mean=self.mean, transform=self.transform)

    @classmethod
    def load(cls, path):
        a = np.load(path)
        return cls(a["mean"], a["transform"])


def rep(x):
    # Last dimension = coverage and biased signed distance. Keep different inputs distinct.
    return torch.stack([x[..., 0].float() * (2 / 255) - 0.5, (x[..., 1].float() - 128) * 0.02], -1)


def rasters(x):
    # [B, 2, H, W, 2] -> [B,H,W,4].
    return rep(x).transpose(1, 2).transpose(2, 3).flatten(-2)


def content_grid(n):
    a = (torch.arange(n, dtype=torch.float32) + 0.5) * 2 / n - 1.0
    return torch.stack(torch.meshgrid(a, a, indexing="xy"), -1).unsqueeze(0)


class Press(nn.Module):
    def __init__(self, dim=20, d=64):
        super().__init__()
        c = 3 * d
        self.style = nn.Sequential(nn.Linear(dim, c), nn.SiLU(), nn.Linear(c, c))
        self.first = nn.Linear(64, d)
        self.enc0 = Mod(d, c)
        self.down1 = nn.Linear(4 * d, 2 * d)
        self.enc1 = Mod(2 * d, c)
        self.down2 = nn.Linear(8 * d, c)
        self.enc2 = Mod(c, c)
        self.global0 = Global(c)
        self.dec2 = Mod(c, c)
        self.up1 = nn.Linear(c, 8 * d)
        self.mix1 = nn.Linear(4 * d, 2 * d)
        self.dec1 = Mod(2 * d, c)
        self.up0 = nn.Linear(2 * d, 4 * d)
        self.mix0 = nn.Linear(2 * d, d)
        self.dec0 = Mod(d, c)
        self.motion = nn.Linear(d, 3)
        self.surface = nn.Sequential(Local(d, 2 * d), nn.SiLU(), nn.Linear(2 * d, 16))
        nn.init.normal_(self.motion.weight, std=0.002)
        nn.init.zeros_(self.motion.bias)
        self.register_buffer("grid", content_grid(128))

    def forward(self, x, style):
        z = self.style(style)[:, None, :]
        h0 = self.enc0(self.first(pack(x, 4)), z)
        h1 = self.enc1(self.down1(pack(h0)), z)
        h = self.enc2(self.down2(pack(h1)), z)
        h = self.dec2(self.global0(h), z)
        h = self.mix1(torch.cat([h1, unpack(self.up1(h))], -1))
        h = self.dec1(h, z)
        h = self.mix0(torch.cat([h0, unpack(self.up0(h))], -1))
        h = self.dec0(h, z)
        flow = self.motion(h)
        # Smooth displacement at the resolution of the optical context, plus local residual.
        flow = torch.cat([8 * torch.tanh(flow[..., :2]), flow[..., 2:]], -1)
        frame = F.interpolate(
            flow.permute(0, 3, 1, 2), scale_factor=4, mode="bilinear", align_corners=False
        ).permute(0, 2, 3, 1)
        dist = x[..., 1::2].permute(0, 3, 1, 2) * 2.5
        result = F.grid_sample(
            dist,
            self.grid + frame[..., :2] / 64,
            mode="bilinear",
            align_corners=False,
            padding_mode="border",
        )
        weight = frame[..., 2].sigmoid()
        guide = result[:, 0] * (1 - weight) + result[:, 1] * weight
        residual = unpack(self.surface(h), 4)[..., 0]
        return guide + residual, guide, flow


def load_press(folder, device="cpu"):
    folder = Path(folder)
    cfg = json.loads((folder / "config.json").read_text())
    model = load_weights(Press(cfg["dim"], cfg["d"]), folder / "model.safetensors", device)
    return model, Space.load(folder / "space.npz"), cfg


def field_loss(out, y):
    pred, base, flow = out
    alpha = y[..., 0].float() / 255
    goal = (y[..., 1].float() - 128) / 20
    importance = 1.3 - 0.14 * goal.abs()
    signed = F.smooth_l1_loss(pred, goal, beta=0.62, reduction="none")
    shape = (signed * importance).mean()
    # Integrated intensity at the edge; the loss is finite on a blank or solid patch.
    score = F.binary_cross_entropy_with_logits(pred * 2.7, alpha)
    ink = (pred * 3.4).sigmoid()
    tone = (alpha.mean((1, 2)) - ink.mean((1, 2))).abs().mean()
    distance = (F.smooth_l1_loss(base, goal, beta=1.0, reduction="none") * importance).mean()
    smooth = (flow[:, 1:] - flow[:, :-1]).abs().mean() + (
        flow[:, :, 1:] - flow[:, :, :-1]
    ).abs().mean()
    return score + 0.40 * shape + 1.25 * tone + 0.095 * distance + 0.010 * smooth


@torch.inference_mode()
def generate(net, x, style, batch=32, details=False):
    dev = next(net.parameters()).device
    style = torch.as_tensor(style, dtype=torch.float32, device=dev).reshape(
        -1, net.style[0].in_features
    )
    if style.size(0) == 1:
        style = style.expand(len(x), -1)
    assert len(style) == len(x)
    results = []
    for j in range(0, len(x), batch):
        z = rasters(torch.as_tensor(x[j : j + batch], device=dev))
        pred, base, flow = net(z, style[j : j + batch])
        pace(dev)
        results.append((pred.cpu().numpy(), base.cpu().numpy(), flow.cpu().numpy()))
    if not results:
        raise ValueError("空の文字列です")
    full = tuple(np.concatenate(k) for k in zip(*results))
    return full if details else full[0]
