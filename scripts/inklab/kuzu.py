"""Trigonometric flow matching on ink. No modern source glyph or stroke grammar."""

import json
import math
from pathlib import Path
import torch
from cool import pace
from torch import nn

from blocks import Global, Local, Mod, Time, pack, unpack, load_weights

BIAS = 0.16
SIGMA = 0.351


class Scribe(nn.Module):
    def __init__(self, labels, books, d=64, planned=False, joining=False, positions=False):
        super().__init__()
        c = 4 * d
        if planned:
            from modes import Plan

            self.plan = Plan(d)
        if positions:
            self.positions = nn.Embedding(4, c)
            self.coord = nn.Linear(6, d)
        if joining:
            self.link = nn.Embedding(3, c, padding_idx=0)
            nn.init.normal_(self.link.weight[1:], std=0.18)
        self.code = nn.Embedding(labels + 1, c)
        self.book = nn.Embedding(books + 1, c)
        self.time = Time(c)
        self.cond = nn.Sequential(nn.Linear(c, c), nn.SiLU(), nn.Linear(c, c))
        self.from_pixels = nn.Linear(16, d)
        self.enc0 = Mod(d, c)
        self.down1 = nn.Linear(4 * d, 2 * d)
        self.enc1 = Mod(2 * d, c)
        self.down2 = nn.Linear(8 * d, c)
        self.center = nn.ModuleList([Mod(c, c) for _ in range(3)])
        self.glimpse = Global(c)
        self.up1 = nn.Linear(c, 8 * d)
        self.mix1 = nn.Linear(4 * d, 2 * d)
        self.dec1 = Mod(2 * d, c)
        self.up0 = nn.Linear(2 * d, 4 * d)
        self.mix0 = nn.Linear(2 * d, d)
        self.dec0 = Mod(d, c)
        self.last = nn.Sequential(Local(d, 2 * d), nn.SiLU(), nn.Linear(2 * d, 16))

    def forward(self, x, t, y, b, chart=None, embedding=None, contact=None):
        token = self.code(y) if embedding is None else embedding
        if contact is not None:
            token = token + self.link(contact)[:, None]
        if hasattr(self, "positions"):
            n = y.size(1)
            roles = [0] if n == 1 else [1] + [2] * (n - 2) + [3]
            token = token + 0.32 * self.positions(torch.tensor(roles, device=x.device))[None]
        z = self.cond(self.time(t)[:, None] + 0.6 * token + 0.23 * self.book(b)[:, None])
        h = self.from_pixels(pack(x[..., None], 4))
        if hasattr(self, "positions"):
            u = torch.linspace(-1, 1, 16, device=x.device)
            v = torch.linspace(-1, 1, n * 16, device=x.device)
            vy, ux = torch.meshgrid(v, u, indexing="ij")
            a = torch.stack(
                [
                    ux,
                    vy,
                    ux.square(),
                    vy.square(),
                    (vy * (n * math.pi)).sin(),
                    (vy * (n * math.pi)).cos(),
                ],
                -1,
            )
            h = h + self.coord(a)[None]
        if chart is not None:
            h = h + self.plan(chart)
        h0 = self.enc0(h, z)
        h1 = self.enc1(self.down1(pack(h0)), z)
        h = self.down2(pack(h1))
        for i, layer in enumerate(self.center):
            h = layer(h, z)
            if i == 1:
                h = self.glimpse(h)
        h = self.mix1(torch.cat((h1, unpack(self.up1(h))), -1))
        h = self.dec1(h, z)
        h = self.mix0(torch.cat((h0, unpack(self.up0(h))), -1))
        h = self.dec0(h, z)
        return unpack(self.last(h), 4)[..., 0]


def load_scribe(folder, device="cpu"):
    folder = Path(folder)
    config = json.loads((folder / "config.json").read_text())
    net = Scribe(
        len(config["classes"]),
        len(config["books"]),
        config["d"],
        config.get("planned", False),
        config.get("joining", False),
        config.get("positions", False),
    )
    if "ink_stats" in config:
        net.ink_stats = tuple(config["ink_stats"])
    return load_weights(net, folder / "model.safetensors", device), config


def loss(net, x, y, b, drop=True, generator=None, chart=None, contact=None):
    dev = x.device
    n = len(x)
    if drop:
        r = torch.rand((2, n), device=dev, generator=generator)
        null = r[0] < 0.12
        y = y * (~null)[:, None]
        letterpress = hasattr(net, "positions")
        b = b * ((r[1] > (0.055 if letterpress else 0.275)) & ~null)
        if chart is not None:
            q = torch.rand((n, 1, 1), device=dev, generator=generator)
            if contact is not None:
                contact = contact * (~null) * (q[:, 0, 0] < 0.88)
            # Teach both layout-only and layout+transcription generation.
            xy = 0.055 if letterpress else 0.26
            y = y * (q[:, 0] > xy)
            b = b * (q[:, 0, 0] > xy)
            chart = chart * (~null)[:, None, None] * (q < (0.78 if letterpress else 0.94))
            chart = chart * (
                (torch.rand((n, 1, 1), device=dev, generator=generator) - 0.5) * 0.28 + 1
            )
    z = torch.randn(x.shape, device=dev, generator=generator)
    # Uniform in angle, stratified within a batch. The time input uses turns of pi/2.
    t = (torch.arange(n, device=dev) + torch.rand((n,), device=dev, generator=generator)) / n
    angle = (t * math.pi / 2)[:, None, None]
    s, c = angle.sin(), angle.cos()
    bias, sigma = getattr(net, "ink_stats", (BIAS, SIGMA))
    f = (x.float() / 255 - bias) / sigma
    target = c * f - s * z
    v = net(c * z + s * f, t, y, b, chart, contact=contact)
    return (v - target).square().mean()


@torch.inference_mode()
def sample(
    net,
    y,
    b,
    seeds,
    steps=28,
    guide=1.65,
    init=None,
    keep=0,
    charts=None,
    embedding=None,
    consistency=0.0,
    contact=None,
    initial_noise=None,
):
    dev = next(net.parameters()).device
    y = torch.as_tensor(y, device=dev, dtype=torch.long)
    b = torch.as_tensor(b, device=dev, dtype=torch.long)
    n, tile = y.shape
    assert len(seeds) == n == len(b)
    if initial_noise is None:
        arr = [
            torch.randn((64 * tile, 64), generator=torch.Generator().manual_seed(int(seed)))
            for seed in seeds
        ]
        x = torch.stack(arr).to(dev)
    else:
        x = torch.as_tensor(initial_noise, device=dev, dtype=torch.float32)
        if x.shape != (n, 64 * tile, 64) or not torch.isfinite(x).all():
            raise ValueError("initial_noise must match the requested column")
    bias, sigma = getattr(net, "ink_stats", (BIAS, SIGMA))
    if init is not None:
        x = x * math.cos(keep * math.pi / 2) + math.sin(keep * math.pi / 2) * (
            (init - bias) / sigma
        )
    if charts is not None:
        charts = torch.as_tensor(charts, device=dev, dtype=torch.float32)
        combined = torch.cat([charts, torch.zeros_like(charts)])
    else:
        combined = None
    h = (1 - keep) / steps
    labels = torch.cat([y, torch.zeros_like(y)])
    books = torch.cat([b, torch.zeros_like(b)])
    supplied = None
    if embedding is not None:
        embedding = torch.as_tensor(embedding, dtype=torch.float32, device=dev).view(n, tile, -1)
        supplied = torch.cat([embedding, net.code(torch.zeros_like(y))])
    links = None
    if contact is not None:
        contact = torch.as_tensor(contact, dtype=torch.long, device=dev)
        if contact.shape != (n,):
            raise ValueError("specify one crossing condition per pair")
        links = torch.cat([contact, torch.zeros_like(contact)])
    if consistency and charts is None:
        raise ValueError("need one 16x16 chart per character for consistency")
    rate = consistency
    window = None
    if isinstance(consistency, tuple):
        policy, rate = consistency[:2]
        if len(consistency) == 3:
            window = consistency[2]
        if policy != "fade":
            raise ValueError("unknown low-frequency projection")
        # Recede smoothly from the character plan in a seam band. The
        # learned column velocity remains active everywhere.
        loc = torch.arange(tile * 64, dtype=x.dtype, device=dev) + 0.5
        inside = (loc > 48) & (loc < tile * 64 - 48)
        dist = ((loc + 32) % 64 - 32).abs()
        fade = 0.5 - 0.5 * torch.cos(math.pi * (dist / 16.0).clip(0.0, 1.0))
        rate = rate * torch.where(inside, fade, 1.0)[None, :, None]

    def vf(x, t):
        if guide == 1:
            v = net(x, x.new_full((n,), t), y, b, charts, embedding, contact)
        else:
            a, u = net(
                torch.cat([x, x]), x.new_full((2 * n,), t), labels, books, combined, supplied, links
            ).chunk(2)
            v = u + guide * (a - u)
        if consistency:
            # Rotate into a clean-image estimate, project the residual in the
            # observable low-resolution coordinates, then damp it near the end.
            sn, cs = math.sin(t * math.pi / 2), math.cos(t * math.pi / 2)
            clean = sn * x + cs * v
            seen = clean.reshape(n, 16 * tile, 4, 16, 4).mean((2, 4))
            e = (charts - bias) / sigma - seen
            update = torch.nn.functional.interpolate(
                e[:, None], scale_factor=4, mode="bilinear", align_corners=False
            )[:, 0]
            if window is not None:
                # Leave the high-frequency denoising trajectory free near
                # t=1. Otherwise forcing an average shape late in sampling
                # leaves unphysical gray patches on the paper.
                start, end, boost, *extra = window
                phase = max(0.0, min(1.0, (t - start) / (end - start)))
                strength = boost * (0.5 + 0.5 * math.cos(math.pi * phase))
                if extra:
                    onset, gate = extra
                    if onset > 0:
                        strength *= 0.5 - 0.5 * math.cos(math.pi * min(t / onset, 1.0))
                    if gate > 0:
                        # Only expand ink near the model's own stroke support.
                        # The projection may still remove surplus ink anywhere.
                        ink = (sigma * clean + bias).clamp(0.0, 1.0)
                        close = torch.nn.functional.max_pool2d(ink, 5, 1, 2)
                        weight = 1.0 - gate * min(t * 2.0, 1.0) * (1.0 - close)
                        update = torch.where(update > 0, update * weight, update)
                update = update * strength
            v = v + rate * cs / (0.075 + cs * cs) * update
        return v

    # Explicit midpoint for the rotated path, with a bounded final estimate.
    for i in range(steps):
        t = keep + i * h
        v = vf(x, t)
        if i + 1 == steps:
            x = math.sin(t * math.pi / 2) * x + math.cos(t * math.pi / 2) * v
        else:
            dt = h * math.pi / 2
            x = x + dt * vf(x + 0.5 * dt * v, t + h * 0.5)
        pace(dev)
    return (x * sigma + bias).clamp(0, 1).cpu().numpy()


def sequence(text, config, book=""):
    if len(text) not in (1, 2):
        raise ValueError("一字または縦に続く二字を指定してください")
    codes = config["classes"]
    missing = "".join(c for c in text if ord(c) not in codes)
    if missing:
        raise ValueError(f"崩し字の学習例が足りません　{missing}")
    if book and book not in config["train_books"]:
        raise ValueError("学習に使われた本のIDを指定してください")
    return [codes.index(ord(c)) + 1 for c in text], config["books"].index(book) + 1 if book else 0
