"""Match component crops across typefaces by cross-view contrastive learning.

Use a positives-only joint identity (never a GJ catalog label). At test
time only the KAGE dictionary is needed. No Unicode class output layer.
"""

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from blocks import Local, load_weights, pack, save_weights, seed_all
from cool import pace
from torch import nn
from torch.nn import functional as F

from . import HOME
from .pairs import CODE, trim


class Stem(nn.Module):
    def __init__(self, cin, d):
        super().__init__()
        self.base = nn.Sequential(nn.Linear(cin, d), nn.LayerNorm(d), nn.SiLU())
        self.conv = nn.Sequential(
            Local(d, d), nn.LayerNorm(d), nn.SiLU(), nn.Linear(d, d)
        )

    def forward(self, x):
        x = self.base(x)
        return x + self.conv(x)


class Reader(nn.Module):
    def __init__(self, width=32, dim=192):
        super().__init__()
        self.a = Stem(16, width)
        self.b = Stem(width * 4, 2 * width)
        self.c = Stem(width * 8, 4 * width)
        self.out = nn.Sequential(
            nn.Flatten(), nn.LayerNorm(36 * width), nn.Linear(36 * width, dim)
        )

    def forward(self, x):
        h = self.a(pack((x[..., None] - 0.18) * 3, 4))
        h = self.b(pack(h))
        h = self.c(pack(h))
        return F.normalize(self.out(h), dim=-1)


def restore(where, device):
    meta = json.loads((where / "config.json").read_bytes())
    return load_weights(
        Reader(meta["width"], meta["dim"]), where / "model.safetensors", device
    )


@torch.no_grad()
def encode(model, ink, batch=256):
    device = next(model.parameters()).device
    output = []
    for j in range(0, len(ink), batch):
        z = torch.as_tensor(ink[j : j + batch], device=device)
        emb = model(z.float() / 255 if z.dtype == torch.uint8 else z)
        output.append(emb.cpu().numpy())
        pace(device)
    return np.vstack(output)


def groups(labels):
    g = defaultdict(list)
    for i, t in enumerate(labels):
        g[int(t)].append(i)
    return g


def setup(device):
    with np.load(HOME / "learn.npz") as d:
        labels = d["c"]
        ink = d["ink"]
    with np.load(HOME / "dictionary.npz") as d:
        lib = d["items"][:, 1]
        bank = d["ink"]
    root = groups(lib)
    data = groups(labels)
    ids = sorted(set(data) & set(root))
    assert all(CODE.get(chr(i), 0) == 0 for i in ids)
    # Extra examples using two deformed instances of arbitrary training
    # glyphs provide a wide range of hard, visually similar negatives.
    inst = np.array(
        [i for i, c in enumerate(lib) if CODE.get(chr(c), 0) == 0 and c not in data],
        np.int32,
    )
    a = [data[i] for i in ids]
    b = [root[i] for i in ids]

    def flatten(seq):
        ranges = np.array(list(map(len, seq)), np.int32)
        return np.concatenate(seq), np.cumsum(ranges) - ranges, ranges

    views, anchors = flatten(a), flatten(b)

    def choose(source, idx):
        arr, offset, count = source
        return arr[
            offset[idx] + (np.random.random(len(idx)) * count[idx]).astype(np.int64)
        ]

    x = torch.as_tensor(ink, device=device)
    y = torch.as_tensor(bank, device=device)

    def sample(n):
        m = n // 4
        s = np.random.choice(len(ids), n - m, replace=False)
        i, j = choose(views, s), choose(anchors, s)
        k = inst[np.random.randint(0, len(inst), m)]
        a = x[torch.as_tensor(i, device=device)]
        b = y[torch.as_tensor(j, device=device)]
        c = y[torch.as_tensor(k, device=device)]
        return torch.cat([a, c, b, c]).float() / 255

    print(
        "trainable identities",
        len(ids),
        "instance-only examples",
        len(inst),
        flush=True,
    )
    return sample


def augment(image):
    n, h, _w = image.shape
    device = image.device
    scale = 2 / h
    axis = torch.linspace(-1 + 1 / h, 1 - 1 / h, h, device=device)
    grid = torch.stack(torch.meshgrid(axis, axis, indexing="xy"), -1)
    p = torch.rand((n, 1, 1, 10), device=device) * 2 - 1
    # Small translation, size, shear and piecewise squeeze like a component.
    warp = (
        p[..., :2] * 1.4 * scale
        + grid * p[..., 2:4] * 0.042
        + grid.flip(-1) * p[..., 4:6] * 0.036
        + (1 - grid.abs()) * p[..., 6:8] * 0.122
    )
    inp = F.grid_sample(image[:, None], grid + warp, align_corners=False)
    delta = p[..., 8:9].abs()
    grow = F.max_pool2d(inp, 3, 1, 1)
    out = inp + (grow - inp) * delta * 0.52
    return (out * (p[..., 9:] * 0.22 + 1.09)).clamp(0, 1)[:, 0]


def sanity():
    with np.load(HOME / "dictionary.npz") as d:
        lib = d["items"][:, 1]
        keep = np.array([CODE.get(chr(c)) == 1 for c in lib])
        ink = d["ink"][keep]
    labels = lib[keep]
    with np.load(HOME / "teachers/noto.npz") as d:
        filt = np.array([CODE[c] == 1 for c in d["c"]])
        queries = np.stack([trim(v) for v in d["ink"][filt]])
        truth = np.array([ord(c) for c in d["c"][filt]])

    def check(net):
        q = encode(net, queries)
        ref = encode(net, ink)
        return float(np.mean(labels[np.argmax(q @ ref.T, 1)] == truth))

    return check


def train(a):
    seed_all(a.seed)
    folder = a.out
    folder.mkdir(exist_ok=True, parents=True)
    device = a.device
    sample = setup(device)
    test = sanity()
    model = Reader(a.width, a.dim).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(
        opt, a.lr, total_steps=a.steps, pct_start=0.07
    )
    target = torch.arange(a.batch, device=device)
    best = -1.0
    t = time.monotonic()
    log = []
    acc = 0.0
    loss_sum = 0.0
    for j in range(1, a.steps + 1):
        model.train()
        opt.zero_grad(set_to_none=True)
        inp = augment(sample(a.batch))
        x, y = model(inp).chunk(2)
        m = (x @ y.T) / a.tau
        loss = (F.cross_entropy(m, target) + F.cross_entropy(m.T, target)) / 2
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
        opt.step()
        scheduler.step()
        acc = acc + (m.detach().argmax(1) == target).float().mean()
        loss_sum = loss_sum + loss.detach()
        pace(device)
        if j in (1, 25, 100, a.steps) or j % a.check == 0:
            model.eval()
            val = test(model)
            span = j - (log[-1]["step"] if log else 0)
            report = {
                "step": j,
                "loss": float(loss_sum) / span,
                "train": float(acc) / span,
                "valid": val,
            }
            acc = loss_sum = 0.0
            log.append(report)
            print(round(time.monotonic() - t, 2), report, flush=True)
            if not np.isfinite(report["loss"]):
                raise FloatingPointError("encoder failed")
            if val > best:
                best = val
                save_weights(model, folder)
                (folder / "config.json").write_text(
                    json.dumps(
                        {**vars(a), "out": folder.name, "selected": report}, indent=2
                    )
                    + "\n"
                )
            (folder / "trace.json").write_text(json.dumps(log, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=HOME / "model")
    p.add_argument("--device", default="cuda")
    p.add_argument("--tau", type=float, default=0.05)
    p.add_argument("--batch", type=int, default=192)
    p.add_argument("--steps", type=int, default=7000)
    p.add_argument("--check", type=int, default=250)
    p.add_argument("--width", type=int, default=32)
    p.add_argument("--dim", type=int, default=192)
    p.add_argument("--lr", type=float, default=0.0018)
    p.add_argument("--seed", type=int, default=9107)
    train(p.parse_args())
