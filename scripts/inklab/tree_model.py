"""A reusable neural operator on typed IDS trees, trained on whole glyphs.

Outputs both cuts in one pass. No glyph ID or Unicode vocabulary embeddings.
The same network can reconstruct a whole form from evidence in other roles.
"""

import json

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import Mod, Global, Local, load_weights, pack, unpack
from ids_tree import ARITY, OPS, SLOTS
from roles import direct_loss
from tree_ridge import SIDE, MAX
from cast_model import thickness
from sources import hash_of

LIFT = 1 + len(OPS)
INDEPENDENT = 1 + len(SLOTS)


def role_ids():
    lookup = np.zeros((2 + len(OPS), MAX), np.int64)
    for i, op in enumerate(OPS):
        for j in range(ARITY[op]):
            lookup[i + 1, j] = 1 + SLOTS.index((op, j))
    lookup[-1] = INDEPENDENT
    return lookup


def box(samples, counts):
    # Variation in the ink at a site indicates how much moving signal
    # that role carries there. The layout is learned separately per role.
    w = np.minimum(counts.astype("float64"), 24.0) ** 0.52
    x = samples.astype("float32")
    m = np.average(x, axis=0, weights=w)
    v = np.average((x - m) ** 2, axis=0, weights=w) ** 0.5
    v = v.mean(0)
    mass = np.maximum(v - 0.55 * np.median(v), 0.0) ** 1.75
    if mass.sum() < 1.0e-6:
        return np.array([[32.0, 56.0], [32.0, 56.0]])
    pair = []
    for axis in (0, 1):
        a = mass.sum(axis)
        lo, hi = np.interp([0.025, 0.975], (a.cumsum() - 0.5 * a) / a.sum(), np.arange(SIDE) + 0.5)
        pair.append([0.5 * (lo + hi), max(7.0, hi - lo)])
    return np.asarray(pair)


def ranges(reg, coefficients, all_whole):
    # Bounds are only a hint. The raw observation is passed unwarped too.
    boxes = np.tile(np.array([[32.0, 56.0], [32.0, 56.0]]), (INDEPENDENT + 1, 1, 1))
    for slot, (op, pos) in enumerate(SLOTS, 1):
        ids = [ix for key, ix in reg.index.items() if len(key) == 3 and key[:2] == (op, pos)]
        if len(ids) >= 4:
            boxes[slot] = box(coefficients[ids, ..., 0], reg.count[ids])
    ids = np.arange(0, len(all_whole), 11)
    boxes[-1] = box(all_whole[ids, ..., 0], np.ones(len(ids)))
    return boxes.astype("float32")


def warp_grids(t):
    a = torch.arange(SIDE, dtype=torch.float32) + 0.5
    xy = torch.stack(torch.meshgrid(a, a, indexing="xy"), -1)
    # dest, source, axis
    width = (t[None, :, :, 1] / t[:, None, :, 1]).clamp(0.27, 3.7)
    offset = t[None, :, :, 0] - width * t[:, None, :, 0]
    return (xy * width[:, :, None, None] + offset[:, :, None, None]) / 32.0 - 1.0


class Grammar(nn.Module):
    def __init__(self, d=56, decoder="block"):
        super().__init__()
        c = 4 * d
        self.register_buffer("roles", torch.as_tensor(role_ids()))
        self.register_buffer("bounds", torch.zeros(INDEPENDENT + 1, 2, 2))
        self.layout = nn.Embedding(LIFT + 1, 48)
        self.origin = nn.Embedding(INDEPENDENT + 1, 20, padding_idx=0)
        self.state = nn.Sequential(nn.Linear(48 + (20 + 5) * MAX, c), nn.SiLU(), nn.Linear(c, c))
        self.read = nn.Linear(4 * 5 * 4 * MAX, d)
        self.location = nn.Parameter(torch.randn(1, 32, 32, d) * 0.015)
        self.enc0 = Mod(d, c)
        self.down1 = nn.Linear(4 * d, 2 * d)
        self.enc1 = Mod(2 * d, c)
        self.down2 = nn.Linear(8 * d, c)
        self.global0 = Global(c)
        self.core = nn.ModuleList([Mod(c, c) for _ in range(3)])
        self.up1 = nn.Linear(c, 8 * d)
        self.mix1 = nn.Linear(d * 4, d * 2)
        self.dec1 = Mod(2 * d, c)
        self.up0 = nn.Linear(2 * d, 4 * d)
        self.mix0 = nn.Linear(d * 2, d)
        self.dec0 = Mod(d, c)
        self.decoder = decoder
        if decoder == "smooth":
            self.ink = nn.Sequential(Local(d, 2 * d), nn.SiLU(), nn.Linear(2 * d, 2 * d))
            self.final = nn.Sequential(Local(d // 2, d // 2), nn.SiLU(), nn.Linear(d // 2, 8))
        elif decoder in ("block", "shared"):
            self.ink = nn.Sequential(Local(d, 2 * d), nn.SiLU(), nn.Linear(2 * d, 32))
        else:
            raise ValueError(decoder)

    def prepare(self, head, source, counts, features, grid):
        # features B,3,3,4,64,64. Last source index means an independent
        # whole, which can itself have been composed by this network.
        b = len(head)
        t = self.roles[head]
        where = torch.stack([source, torch.full_like(source, INDEPENDENT)], 2)
        crop = grid[t[:, :, None], where]
        native = features[:, :, 1:].reshape(-1, 4, SIDE, SIDE)
        adapted = F.grid_sample(native, crop.reshape(-1, SIDE, SIDE, 2), align_corners=False)
        h = adapted.view(b, MAX, 2, 4, SIDE, SIDE)
        x = torch.cat([features, h], 2).reshape(b, -1, SIDE, SIDE).permute(0, 2, 3, 1)
        enc = torch.cat(
            [self.origin(source), torch.log1p(counts[:, :, :2]) * 0.35, (counts > 0).float()], -1
        )
        meta = torch.cat([self.layout(head), enc.flatten(1)], -1)
        return self.read(pack(x)) + self.location, self.state(meta)[:, None, :]

    def forward(self, head, source, counts, features, grid=None):
        if grid is None:
            grid = warp_grids(self.bounds.cpu()).to(head.device)
        h, z = self.prepare(head, source, counts, features, grid)
        a = self.enc0(h, z)
        b = self.enc1(self.down1(pack(a)), z)
        g = self.down2(pack(b))
        for j, layer in enumerate(self.core):
            g = layer(g, z)
            if j == 0:
                g = self.global0(g)
        g = self.dec1(self.mix1(torch.cat((b, unpack(self.up1(g))), -1)), z)
        g = self.dec0(self.mix0(torch.cat((a, unpack(self.up0(g))), -1)), z)
        if self.decoder in ("block", "shared"):
            raw = unpack(self.ink(g), 4).permute(0, 3, 1, 2)
            if self.decoder == "block":
                return raw
            # Four phases along each axis share a low-frequency signed
            # field. The [1,2,2,2,1] stencil has exact zeros at periods
            # two and four. A small residual preserves thin strokes.
            p = F.pad(raw, (2, 2, 2, 2))
            z = p[..., :-4] + p[..., 4:] + 2 * (p[..., 1:-3] + p[..., 2:-2] + p[..., 3:-1])
            q = z[:, :, :-4] + z[:, :, 4:] + 2 * (z[:, :, 1:-3] + z[:, :, 2:-2] + z[:, :, 3:-1])
            return q * (0.97 / 64.0) + 0.03 * raw
        # Share samples across adjacent output patches at both scales.
        x = unpack(self.final(unpack(self.ink(g)))).permute(0, 3, 1, 2)
        # Separable tent filter on the signed field. A logit gradient is
        # allowed at a hairline, a per-pixel change of phase is suppressed.
        p = F.pad(x, (1, 1, 1, 1))
        z = p[:, :, :, :-2] + 2 * p[:, :, :, 1:-1] + p[:, :, :, 2:]
        return (z[:, :, :-2] + 2 * z[:, :, 1:-1] + z[:, :, 2:]) * (1.0 / 16.0)


def ink(pred):
    return (pred * 3.15).sigmoid()


def measure(pred, truth, criterion="raw"):
    p = pred.flatten(0, 1)
    y = truth.flatten(0, 1)
    target = y[..., 0].float() / 255.0
    a = ink(p)
    loss = direct_loss(p, y)
    if criterion == "raw":
        shape = 0.028 * abs(thickness(a) - thickness(target)).mean()
    elif criterion == "local":
        # A global deficit of crossings can be paid with dither anywhere
        # on the line. Match changes in ink at their actual locations.
        da = a - target
        grad = abs(da[:, 1:] - da[:, :-1]).mean() + abs(da[:, :, 1:] - da[:, :, :-1]).mean()
        shape = 0.42 * grad
    else:
        raise ValueError(criterion)
    # The directions are shared but the ink balance of the two styles
    # is not interchangeable. Measure the change in each four-pixel tile.
    delta = (a - target).reshape(len(pred), 2, 32, 4, 32, 4).mean((3, 5))
    contrast = abs(delta[:, 0] - delta[:, 1]).mean()
    return loss + shape + 0.30 * contrast


def read_model(root, device="cpu", folder=None):
    folder = folder or root / "tree"
    cfg = json.loads((folder / "config.json").read_text())
    assert hash_of(root / "tree-effects/config.json") == cfg["effects"]
    return load_weights(
        Grammar(cfg["d"], cfg.get("decoder", "block")), folder / "model.safetensors", device
    ), cfg
