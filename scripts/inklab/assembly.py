"""Synthesize an optical correction from isolated parts and role exemplars.

A displacement branch keeps each donor crisp. A signed-field branch can
reconstruct ink even if no suitable donor exists for a role.
"""

import json
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import Local, Mod, Global, pack, unpack, load_weights
from cool import pace
from press import content_grid


class Assemble(nn.Module):
    def __init__(self, d=48):
        super().__init__()
        c = d * 4
        self.condition = nn.Sequential(nn.Linear(4, c), nn.SiLU(), nn.Linear(c, c))
        self.start = nn.Linear(96, d)
        self.low = Mod(d, c)
        self.down1 = nn.Linear(d * 4, d * 2)
        self.middle = Mod(d * 2, c)
        self.down2 = nn.Linear(d * 8, c)
        self.core = nn.ModuleList([Mod(c, c) for _ in range(3)])
        self.cross = Global(c)
        self.up1 = nn.Linear(c, d * 8)
        self.skip1 = nn.Linear(d * 4, d * 2)
        self.near = Mod(d * 2, c)
        self.up0 = nn.Linear(d * 2, d * 4)
        self.skip0 = nn.Linear(d * 2, d)
        self.fine = Mod(d, c)
        self.motion = nn.Sequential(Local(d, d), nn.SiLU(), nn.Linear(d, 6))
        self.field = nn.Sequential(Local(d, d * 2), nn.SiLU(), nn.Linear(d * 2, 16))
        nn.init.zeros_(self.motion[-1].weight)
        nn.init.zeros_(self.motion[-1].bias)
        nn.init.zeros_(self.field[-1].bias)
        self.register_buffer("grid", content_grid(128))

    def forward(self, planes, flags):
        # B x proposals x sides x rows x columns
        x = planes.float() / 255
        f = pack(x.flatten(1, 2).permute(0, 2, 3, 1) * 1.8 - 0.28, 4)
        z = self.condition(flags * 2 - 1)[:, None, :]
        lo = self.low(self.start(f), z)
        mid = self.middle(self.down1(pack(lo)), z)
        h = self.down2(pack(mid))
        for i, layer in enumerate(self.core):
            h = layer(h, z)
            if i == 0:
                h = self.cross(h)
        h = self.near(self.skip1(torch.cat([unpack(self.up1(h)), mid], -1)), z)
        h = self.fine(self.skip0(torch.cat([unpack(self.up0(h)), lo], -1)), z)
        movement = self.motion(h)
        t = F.interpolate(
            movement.permute(0, 3, 1, 2), scale_factor=4, mode="bilinear", align_corners=False
        )
        motion = 5.0 * torch.tanh(t[:, :4].reshape(-1, 2, 128, 128))
        # Two soft decisions, one per side. Favor the crisp exemplar over the
        # sometimes blurry role mean. The isolated form is always available.
        weight = (t[:, 4:] + 1.25).sigmoid()
        value = torch.lerp(x[:, 0], x[:, 1], weight)
        moved = F.grid_sample(
            value.reshape(-1, 1, 128, 128),
            self.grid + motion.permute(0, 2, 3, 1) / 64,
            padding_mode="zeros",
            align_corners=False,
        )
        guide = moved.reshape(-1, 2, 128, 128).amax(1)
        detail = unpack(self.field(h), 4)[..., 0]
        pred = 1.9 * (guide - 0.5) + detail
        return pred, guide, movement


def objective(result, truth):
    pred, guide, motion = result
    ink = truth[..., 0].float() / 255
    ref = (truth[..., 1].float() - 128) / 20
    alpha = torch.sigmoid(pred * 3)
    dice = 1.0 - (2 * (alpha * ink).sum((1, 2)) + 1) / (
        (alpha.square() + ink.square()).sum((1, 2)) + 1
    )
    value = F.binary_cross_entropy_with_logits(pred * 2.6, ink)
    shape = F.smooth_l1_loss(pred, ref, beta=0.7, reduction="none")
    signed = (shape * (1.2 - 0.135 * ref.abs())).mean()
    area = (alpha.mean((1, 2)) - ink.mean((1, 2))).abs().mean()
    smooth = (motion[:, 1:] - motion[:, :-1]).abs().mean() + (
        motion[:, :, 1:] - motion[:, :, :-1]
    ).abs().mean()
    sharp = F.smooth_l1_loss(guide, ink, beta=0.24)
    return value + 0.32 * signed + 0.46 * dice.mean() + 1.1 * area + 0.38 * sharp + 0.023 * smooth


def detach_roles(x, flags, hide):
    # Hide each role independently so the network also learns to operate
    # on new components with no compound exemplar.
    x = x.clone()
    x[:, 1:] = torch.where(hide[:, None, :, None, None], x[:, :1], x[:, 1:])
    z = torch.cat([flags[:, :2], flags[:, 2:] * (~hide)], -1)
    return x, z


def read_inputs(data, style, split, labels=True):
    from pieces_data import STYLES

    rows = data.rows[split]
    folder = data.folder / (STYLES[style] + "-" + split)
    planes = np.load(folder / "input.npy", mmap_mode="r")
    index = np.load(folder / "meta.npz")["donor"]
    meta = np.array([[style, int(q[0] == "⿱")] for _, q, _ in rows], np.float32)
    flags = np.concatenate([meta, (index >= 0).astype("float32")], 1)
    if not labels:
        return planes, flags
    return planes, flags, data.source[style][[data.index[c] for c, _, _ in rows]]


def load_assembly(folder, device="cpu"):
    folder = Path(folder)
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(Assemble(cfg["d"]), folder / "model.safetensors", device)


@torch.inference_mode()
def compose(model, x, flags, batch=24, isolated=False):
    dev = next(model.parameters()).device
    out = []
    for j in range(0, len(x), batch):
        inputs = torch.tensor(x[j : j + batch], device=dev)
        f = torch.as_tensor(flags[j : j + batch], device=dev)
        if isolated:
            inputs, f = detach_roles(inputs, f, torch.ones_like(f[:, :2], dtype=torch.bool))
        pred, guide, _ = model(inputs, f)
        pace(dev)
        out.append((pred.cpu().numpy(), guide.cpu().numpy()))
    return tuple(np.concatenate(v) for v in zip(*out))
