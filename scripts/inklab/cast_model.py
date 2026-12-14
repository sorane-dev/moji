"""Inference from two role-specific fragments and fourteen common gauges.

Coordinates are cell edges in [0,128], with the composition axis along x.
Each donor has an independent inverse displacement map in the destination
frame. A second distance head has no restriction on contour topology.
"""

from pathlib import Path
import json

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import Global, Local, Mod, pack, unpack, load_weights
from cool import pace
from peel import lattice
from press import Space
from sources import hash_of


def destination(layout, box, base):
    dest = layout + 0.35 * (box - base)
    left = dest[..., :2].clamp(-2.0, 120.0)
    end = torch.maximum(dest[..., 2:].clamp(5.0, 130.0), left + 4.0)
    return torch.cat([left, end], -1)


def sample(s, coords, scale, shift, visible):
    # Bilinear interpolation. Outside the cell the paper is white.
    n = len(s)
    g = (coords * scale[:, :, None, None] + shift[:, :, None, None]) / 64.0 - 1.0
    q = F.grid_sample(s.reshape(2 * n, 1, 128, 128) + 6.35, g.flatten(0, 1), align_corners=False)
    z = q.reshape(n, 2, 128, 128) - 6.35
    # A Euclidean distance changes with magnification. The geometric
    # mean gives a neutral estimate before direction-specific correction.
    z = z / scale.prod(-1).clamp(0.45, 2.2).sqrt()[:, :, None, None]
    return torch.where(visible[:, :, None, None], z.clamp(-6.35, 6.35), -6.35)


def alpha(z):
    return (0.5 + z).clamp(0.0, 1.0)


class Cast(nn.Module):
    def __init__(self, d=64, dim=20):
        super().__init__()
        c = 3 * d
        self.traits = nn.Sequential(nn.Linear(dim + 19, c), nn.SiLU(), nn.Linear(c, c))
        self.first = nn.Linear(96, d)
        self.enc0 = Mod(d, c)
        self.down1 = nn.Linear(4 * d, 2 * d)
        self.enc1 = Mod(2 * d, c)
        self.down2 = nn.Linear(8 * d, c)
        self.enc2 = Mod(c, c)
        self.wide = Global(c)
        self.dec2 = Mod(c, c)
        self.up1 = nn.Linear(c, 8 * d)
        self.mix1 = nn.Linear(4 * d, 2 * d)
        self.dec1 = Mod(2 * d, c)
        self.up0 = nn.Linear(2 * d, 4 * d)
        self.mix0 = nn.Linear(2 * d, d)
        self.dec0 = Mod(d, c)
        self.motion = nn.Sequential(Local(d, d), nn.SiLU(), nn.Linear(d, 7))
        self.free = nn.Sequential(Local(d, 2 * d), nn.SiLU(), nn.Linear(2 * d, 16))
        nn.init.normal_(self.motion[-1].weight, std=0.002)
        nn.init.zeros_(self.motion[-1].bias)
        self.register_buffer("xy", lattice(128))

    def forward(self, content, samples, layout, box, base, style, vertical, visible):
        n = len(content)
        s = (samples.float() - 128.0) / 20.0
        target = destination(layout, box, base)
        scale = ((box[:, :, 2:] - box[:, :, :2]) / (target[:, :, 2:] - target[:, :, :2])).clamp(
            0.25, 4.0
        )
        shift = box[:, :, :2] - scale * target[:, :, :2]
        placed = sample(s, self.xy, scale, shift, visible)
        appearance = torch.cat([content.float() / 255.0, alpha(placed), placed / 5.0], 1)
        x = appearance.permute(0, 2, 3, 1)
        aux = (torch.cat([box - base, base - layout], 2) / 14.0).clamp(-2.5, 2.5)
        aux = aux.masked_fill(~visible[:, :, None], 0.0).flatten(1)
        z = self.traits(torch.cat([style, vertical.float()[:, None], visible.float(), aux], 1))[
            :, None, :
        ]
        a = self.enc0(self.first(pack(x, 4)), z)
        b = self.enc1(self.down1(pack(a)), z)
        h = self.enc2(self.down2(pack(b)), z)
        h = self.dec2(self.wide(h), z)
        h = self.dec1(self.mix1(torch.cat([b, unpack(self.up1(h))], -1)), z)
        h = self.dec0(self.mix0(torch.cat([a, unpack(self.up0(h))], -1)), z)
        move = self.motion(h)
        flow = 8.0 * torch.tanh(move[..., :4])
        layer = torch.cat([flow, 1.2 * torch.tanh(move[..., 4:6]), move[..., 6:]], -1)
        high = F.interpolate(
            layer.permute(0, 3, 1, 2), scale_factor=4, mode="bilinear", align_corners=False
        )
        coords = self.xy + high[:, :4].view(n, 2, 2, 128, 128).permute(0, 1, 3, 4, 2)
        pieces = sample(s, coords, scale, shift, visible) + high[:, 4:6] * visible[:, :, None, None]
        hint = pieces.amax(1)
        free = unpack(self.free(h), 4)[..., 0]
        trust = high[:, 6].sigmoid() * visible.any(1)[:, None, None]
        field = trust * hint + (1.0 - trust) * free
        return dict(
            field=field,
            free=free,
            hint=hint,
            affine=placed.amax(1),
            pieces=pieces,
            move=layer,
            dest=target,
            trust=trust,
            visible=visible,
        )


def thickness(ink):
    # Approximate counts of distinct dark runs along the 256 scan lines.
    # Partial edge coverage is retained and one-pixel hairlines count.
    u = (ink[:, :, 1:] - ink[:, :, :-1]).abs().sum(2)
    v = (ink[:, 1:] - ink[:, :-1]).abs().sum(1)
    return torch.cat([u, v], 1).view(-1, 32, 8).mean(2) * 0.5


def loss(result, goal):
    a = alpha(goal)
    weight = 1.22 - 0.135 * goal.abs()

    def compare(p):
        band = F.smooth_l1_loss(p, goal, beta=0.72, reduction="none") * weight
        logits = F.binary_cross_entropy_with_logits(3.05 * p, a, reduction="none")
        return (0.39 * band + logits).mean((1, 2))

    main = compare(result["field"])
    fallback = compare(result["free"])
    moved = compare(result["hint"]) * result["visible"].all(1)
    now = (result["field"] * 3.8).sigmoid()
    area = (a.mean((1, 2)) - now.mean((1, 2))).abs()
    cuts = (thickness(now) - thickness(a)).abs().mean()
    v = result["move"][..., :6]
    rough = (v[:, 1:] - v[:, :-1]).abs().mean() + (v[:, :, 1:] - v[:, :, :-1]).abs().mean()
    return (
        (main + 0.17 * fallback + 0.13 * moved + 1.05 * area).mean() + 0.031 * cuts + 0.022 * rough
    )


def get(root, device="cpu", folder=None):
    folder = Path(folder or root / "cast")
    cfg = json.loads((folder / "config.json").read_text())
    if hash_of(folder / "space.npz") != cfg["space"]:
        raise ValueError("style basis mismatch")
    model = load_weights(Cast(cfg["d"], cfg["dim"]), folder / "model.safetensors", device)
    return model, Space.load(folder / "space.npz"), cfg


def tensors(batch, space, device, mask=(True, True)):
    style = space.encode(batch["chart"])
    flags = torch.as_tensor(mask, device=device, dtype=torch.bool)
    if flags.ndim == 1:
        flags = flags.view(1, 2).expand(len(batch["content"]), 2)

    def convert(k):
        t = torch.as_tensor(batch[k], device=device)
        if t.is_floating_point():
            t = t.float()
        return t

    return (
        *(convert(k) for k in ("content", "samples", "layout", "box", "base")),
        torch.as_tensor(style, device=device)[None].expand(len(flags), -1),
        convert("vertical"),
        flags,
    )


@torch.inference_mode()
def draw(net, space, data, mask=(True, True), batch=24, keys=("field",)):
    dev = next(net.parameters()).device
    inputs = tensors(data, space, dev, mask)
    values = {k: [] for k in keys}
    for j in range(0, len(inputs[0]), batch):
        y = net(*(v[j : j + batch] for v in inputs))
        for k in keys:
            values[k].append(y[k].cpu().numpy())
        pace(dev)
    return {k: np.concatenate(v) for k, v in values.items()}


def undo(x, turn):
    v = x.copy()
    v[turn] = np.swapaxes(v[turn], -2, -1)
    return v


def pixels(z):
    return np.rint((z + 0.5).clip(0, 1) * 255).astype(np.uint8)
