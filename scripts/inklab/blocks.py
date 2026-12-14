"""Small differentiable image operators. All image features are channels-last.

A packed 3x3 neighborhood followed by a matrix multiply gives a genuine
convolution, and works for backward on machines without MIOpen wrw kernels.
"""

import math
import random

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F


def seed_all(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(min(6, torch.get_num_threads()))


def pack(x, q=2):
    n, h, w, c = x.shape
    return x.view(n, h // q, q, w // q, q, c).transpose(2, 3).reshape(n, h // q, w // q, c * q * q)


def unpack(x, q=2):
    n, h, w, d = x.shape
    return x.view(n, h, w, q, q, d // q**2).transpose(2, 3).reshape(n, h * q, w * q, -1)


def patches(x):
    n, h, w, c = x.shape
    return (
        F.pad(x, (0, 0, 1, 1, 1, 1))
        .unfold(1, 3, 1)
        .unfold(2, 3, 1)
        .permute(0, 1, 2, 4, 5, 3)
        .reshape(n, h, w, c * 9)
    )


class Local(nn.Linear):
    def __init__(self, cin, cout, bias=True):
        super().__init__(9 * cin, cout, bias=bias)

    def forward(self, x):
        # At inference on CPU use the vendor CPU kernels for the same operator.
        if not x.is_cuda:
            k = self.weight.reshape(self.out_features, 3, 3, -1).permute(0, 3, 1, 2)
            return F.conv2d(x.permute(0, 3, 1, 2), k, self.bias, padding=1).permute(0, 2, 3, 1)
        return F.linear(patches(x), self.weight, self.bias)


class Time(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.register_buffer("freq", torch.exp(torch.linspace(0, math.log(256), d // 2)))
        self.net = nn.Sequential(nn.Linear(d, d), nn.SiLU(), nn.Linear(d, d))

    def forward(self, t):
        a = t.view(-1, 1) * self.freq
        return self.net(torch.cat((a.cos(), a.sin()), -1))


class Mod(nn.Module):
    """Local residual + spatial FiLM. A separate condition for each vertical tile."""

    def __init__(self, c, dc, ratio=1):
        super().__init__()
        self.norm = nn.LayerNorm(c, elementwise_affine=False)
        self.affine = nn.Linear(dc, 2 * c)
        self.net = nn.Sequential(Local(c, c * ratio), nn.SiLU(), nn.Linear(c * ratio, c))
        nn.init.zeros_(self.net[-1].bias)
        nn.init.normal_(self.net[-1].weight, std=0.015)

    def forward(self, x, cond):
        n, h, w, c = x.shape
        shift, scale = self.affine(cond).chunk(2, dim=-1)
        z = self.norm(x).reshape(n, cond.size(1), -1, c)
        z = z * (1 + scale.unsqueeze(2)) + shift.unsqueeze(2)
        return x + self.net(z.reshape(x.shape))


class Global(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.norm = nn.LayerNorm(c)
        self.qkv = nn.Linear(c, 3 * c)
        self.out = nn.Linear(c, c)
        nn.init.normal_(self.out.weight, std=0.015)

    def forward(self, x):
        n, h, w, c = x.shape
        q, k, v = (
            self.qkv(self.norm(x)).view(n, h * w, 3, c // 32, 32).permute(2, 0, 3, 1, 4).unbind()
        )
        z = ((q @ k.transpose(-1, -2)) * 32**-0.5).softmax(-1) @ v
        return x + self.out(z.transpose(1, 2).reshape(n, h, w, c))


@torch.no_grad()
def ema_update(shadow, source, rate):
    torch._foreach_lerp_(list(shadow.parameters()), list(source.parameters()), 1 - rate)


def save_weights(model, folder, name="model"):
    from safetensors.torch import save_file

    tmp = folder / (name + ".tmp")
    save_file({k: v.detach().cpu().contiguous() for k, v in model.state_dict().items()}, tmp)
    tmp.replace(folder / (name + ".safetensors"))


def load_weights(model, path, device):
    from safetensors.torch import load_file

    model.load_state_dict(load_file(path))
    return model.eval().to(device)
