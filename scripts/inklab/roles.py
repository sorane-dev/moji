"""From role tokens to printable images without consulting any font.

The learned effects are not crops. Each covers the entire square and
can be negative. A nonlinear decoder predicts the interaction of the two
terms with the cut and with each other.
"""

from functools import lru_cache
import json
import math

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import Local, Global, Mod, Time, load_weights, pack, unpack
from cool import pace
from role_data import Lexicon, STYLES
from sources import ROOT, hash_of


def context(counts, formulas):
    # Discrete evidence count, indicators for structure and style. No
    # geometric features or coordinates of either part are input here.
    v = np.array([[float(q[0] == "⿱")] for q in formulas])
    return np.column_stack((v, np.log1p(counts) / 3.0 - 1.0, (counts > 0) * 1.0)).astype(np.float32)


def format_codes(terms, attrs, style):
    batch = torch.arange(len(style), device=style.device)
    z = terms.float()
    p = z[batch, :, style]
    other = z[batch, :, 1 - style]
    feat = torch.cat([p, other], 1)
    flags = torch.cat((attrs, style[:, None].float()), -1)
    return feat, flags


def attach(feat, raw, styles):
    """Append whole training witnesses ordered like the linear effects."""
    z = raw.float()
    z[..., 0] /= 255
    z[..., 1] = (z[..., 1] - 128) / 96
    i = torch.arange(len(z), device=z.device)
    return torch.cat([feat, z[i, :, styles], z[i, :, 1 - styles]], 1)


def nearest(feat):
    # A strong baseline using the linear sum alone.
    return F.interpolate(
        feat[:, :2, ..., 0].sum(1, keepdim=True),
        scale_factor=2,
        mode="bicubic",
        align_corners=False,
    )[:, 0].clamp(0.0, 1.0)


def encoding(feat):
    return pack(feat.permute(0, 2, 3, 1, 4).flatten(3), 2)


class Reader(nn.Module):
    def __init__(self, d=40, flow=False, witness=False):
        super().__init__()
        self.flow = flow
        c = 4 * d
        self.condition = nn.Sequential(nn.Linear(6, c), nn.SiLU(), nn.Linear(c, c))
        if flow:
            self.time = Time(c)
            self.signal = nn.Linear(16, d)
        # A weak learned spatial prior, shared across all character identities.
        self.location = nn.Parameter(torch.randn(1, 32, 32, d) * 0.015)
        self.start = nn.Linear(32, d)
        self.extra = nn.Linear(32, d, bias=False) if witness else None
        self.low = Mod(d, c)
        self.down1 = nn.Linear(d * 4, d * 2)
        self.mid = Mod(d * 2, c)
        self.down2 = nn.Linear(d * 8, c)
        self.core = nn.ModuleList([Mod(c, c) for _ in range(3)])
        self.cross = Global(c)
        self.up1 = nn.Linear(c, d * 8)
        self.skip1 = nn.Linear(d * 4, d * 2)
        self.near = Mod(d * 2, c)
        self.up0 = nn.Linear(d * 2, d * 4)
        self.skip0 = nn.Linear(d * 2, d)
        self.fine = Mod(d, c)
        self.last = nn.Sequential(Local(d, d * 2), nn.SiLU(), nn.Linear(d * 2, 16))

    def prepare(self, feat, flags):
        h = self.start(encoding(feat[:, :4])) + self.location
        if self.extra is not None:
            h = h + self.extra(encoding(feat[:, 4:]))
        return h, self.condition(flags)

    def features(self, h, z, x=None, t=None):
        if self.flow:
            h = h + self.signal(pack(x[..., None], 4))
            z = z + self.time(t)
        z = z[:, None]
        a = self.low(h, z)
        b = self.mid(self.down1(pack(a)), z)
        h = self.down2(pack(b))
        for j, block in enumerate(self.core):
            h = block(h, z)
            if j == 0:
                h = self.cross(h)
        h = self.near(self.skip1(torch.cat((unpack(self.up1(h)), b), -1)), z)
        h = self.fine(self.skip0(torch.cat((unpack(self.up0(h)), a), -1)), z)
        return h

    def forward(self, h, z, x=None, t=None):
        return unpack(self.last(self.features(h, z, x, t)), 4)[..., 0]


def direct_loss(pred, truth):
    ink = truth[..., 0].float() / 255
    target = (truth[..., 1].float() - 128) / 20
    alpha = torch.sigmoid(pred * 3.1)
    axes = (1, 2)
    dice = 1.0 - (2 * (alpha * ink).sum(axes) + 1) / ((alpha.square() + ink.square()).sum(axes) + 1)
    shape = (
        F.smooth_l1_loss(pred, target, beta=0.72, reduction="none") * (1.0 - 0.12 * target.abs())
    ).mean()
    difference = alpha - ink
    amount = difference.mean(axes).abs().mean()
    balance = sum(difference.mean(k).abs().mean() for k in axes)
    return (
        F.binary_cross_entropy_with_logits(pred * 2.6, ink)
        + 0.47 * dice.mean()
        + 0.31 * shape
        + 0.83 * amount
        + 0.20 * balance
    )


def as_ink(pred):
    return torch.sigmoid(pred * 3.15)


def flow_loss(net, code, truth, rng=None):
    ink = truth[..., 0].float() / 255
    sdf = (truth[..., 1].float() - 128) / 20
    x = (ink * 0.72 + 0.28 * (0.5 + 0.22 * sdf).clamp(0.0, 1.0) - 0.255) / 0.399
    n = len(x)
    z = torch.randn(x.shape, generator=rng, device=x.device)
    t = (torch.arange(n, device=x.device) + torch.rand(n, device=x.device, generator=rng)) / n
    angle = t[:, None, None] * (math.pi * 0.5)
    s, c = angle.sin(), angle.cos()
    v = net(*code, x * s + z * c, t)
    err = v - (x * c - z * s)
    diff = c * err
    return (
        err.square().mean()
        + 0.12 * (diff.abs() * (1.0 - sdf.abs() * 0.25).clamp_min(0)).mean()
        + 0.13 * diff.mean((1, 2)).abs().mean()
    )


@torch.inference_mode()
def synthesize(net, code, seeds, steps=18):
    if not net.flow:
        return as_ink(net(*code))
    if not 3 <= steps <= 60:
        raise ValueError("段数を 3〜60 で指定してください")
    device = code[0].device
    x = torch.stack(
        [torch.randn(128, 128, generator=torch.Generator().manual_seed(int(s))) for s in seeds]
    ).to(device)
    dt = math.pi / (2 * steps)
    c, s = math.cos(0.5 * dt), math.sin(0.5 * dt)
    for i in range(steps):
        t = x.new_full((len(x),), i / steps)
        v = net(*code, x, t)
        if i == steps - 1:
            x = x * math.cos(dt) + v * math.sin(dt)
        else:
            x = x + 2 * s * net(*code, c * x + s * v, t + 0.5 / steps)
        pace(device)
    return (((x * 0.399 + 0.255) - 0.5) * 1.22 + 0.5).clamp(0.0, 1.0)


def model_name(flow=False, witness=False, transform=""):
    if transform:
        return "role-" + transform
    return ("role-flow" if flow else "role-direct") + ("-witness" if witness else "")


def model(root, flow, device, witness=False, transform=""):
    path = root / model_name(flow, witness, transform)
    cfg = json.loads((path / "config.json").read_text())
    if transform:
        from transport import Transfer

        if cfg.get("transform") != transform:
            raise ValueError("モデルの種類を確認してください")
        wrap = Transfer(cfg["d"], warp=transform != "counted", counts=transform != "moved")
    else:
        wrap = Reader(cfg["d"], flow, witness)
    net = load_weights(wrap, path / "model.safetensors", device)
    return net, cfg, hash_of(path / "model.safetensors")


class Tokens:
    def __init__(self, root=ROOT, device="cpu", flow=False, witness=False, transform=""):
        self.root = root
        self.bank = Lexicon(root)
        if transform and flow:
            raise ValueError("確率生成と用例の移動は別の方式です")
        self.net, self.cfg, self.fingerprint = model(root, flow, device, witness, transform)
        self.witness = self.sections = None
        if witness or transform:
            from role_witness import Witness

            self.witness = Witness(root, self.bank)
            if self.cfg.get("witness") != self.witness.version:
                raise ValueError("用例の版が学習時と異なります")
        if transform:
            from sections import Sections

            self.sections = Sections(root, self.bank, self.witness)
            if self.cfg.get("sections") != self.sections.version:
                raise ValueError("断面辞書の版が異なります")
        self.device = device
        if self.cfg["lexicon"] != self.bank.version:
            raise ValueError("辞書の版が学習時と異なります")

    @torch.inference_mode()
    def generate(
        self,
        formulas,
        style="mincho",
        seeds=None,
        steps=18,
        method="strict",
        include_sources=False,
        diagnostics=None,
    ):
        if not formulas:
            raise ValueError("構成式を入力してください")
        if seeds is None:
            seeds = range(620183, 620183 + len(formulas))
        if len(seeds) != len(formulas):
            raise ValueError("乱数と式の個数に差があります")
        from role_lookup import codes

        data, count, details = codes(self.bank, self.root, formulas, method)

        def arr(x):
            return torch.as_tensor(x, device=self.device)

        styles = arr([STYLES.index(style)] * len(formulas))
        feat, flags = format_codes(arr(data), arr(context(count, formulas)), styles)
        if self.witness is not None:
            if method != "strict":
                raise ValueError("代表例の参照は基本辞書で使えます")
            raw, letters = self.witness.query(formulas)
            feat = attach(feat, arr(raw), styles)
            for row, names in zip(details, letters, strict=True):
                for entry, name in zip(row, names, strict=True):
                    entry["witness"] = str(name)

        def mask(a):
            return torch.round(a * 255.0).to(torch.uint8).cpu().numpy()

        if self.sections is not None:
            from transport import ordered

            section, source = self.sections.query(formulas)
            params = ordered(arr(section), arr(source), styles)
            out = self.net(feat, flags, *params)
            pred = as_ink(out[0])
            if diagnostics is not None:
                diagnostics["profiles"] = params[0][:, :2].sum(1).cpu().numpy()
                if len(out) > 1:
                    diagnostics.update(
                        base=mask(as_ink(out[1])),
                        moved=mask(as_ink(out[2])),
                        trust=mask(out[3]),
                        displacement=out[4].cpu().numpy(),
                        parts=mask(as_ink(out[5])),
                    )
        else:
            pred = synthesize(self.net, self.net.prepare(feat, flags), seeds, steps)
        support = np.asarray(
            [
                [z["source"]["examples"] if z["regime"] in ("strict", "more") else 0 for z in row]
                for row in details
            ]
        )
        result = mask(pred), mask(nearest(feat)), support
        return (*result, details) if include_sources else result


@lru_cache(maxsize=2)
def _load(root, device, flow, witness, transform, version):
    return Tokens(root, device, flow, witness, transform)


def load(root=ROOT, device="cpu", flow=False, witness=False, transform=""):
    file = root / model_name(flow, witness, transform) / "model.safetensors"
    return _load(root, device, flow, witness, transform, file.stat().st_mtime_ns)
