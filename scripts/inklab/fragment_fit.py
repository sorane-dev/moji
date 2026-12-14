"""Learn how two role vocabularies adapt to a new neighbor.

Inference uses estimated placements and appearances of both roles. Only
training compounds can vote. The position and appearance of each training
row are omitted from its own role means and variance estimates. The latent
partition of the training dictionary is fitted jointly on that same split.
"""

import argparse
from pathlib import Path
import json
from time import monotonic
import copy

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from pieces_data import STYLES
from role_data import make_index, keys
from blocks import seed_all, ema_update, save_weights, load_weights
from sources import ROOT, hash_of


def vocabulary(cross):
    if cross is True:
        return "joint"
    if not cross:
        return "role"
    if cross in ("role", "joint", "routed", "layer"):
        return cross
    raise ValueError("分割法が不明です")


def separator_args(ap):
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--cross", action="store_true", help="share symbols across positions")
    for name in ("routed", "layer"):
        g.add_argument("--" + name, dest="cross", action="store_const", const=name)


class Dictionary:
    def __init__(self, root, cross=False):
        self.folder = root / (vocabulary(cross) + "-parts")
        data = json.loads((root / "pieces/ids.json").read_text())
        self.rows = data["splits"]["train"]
        self.check = json.loads((self.folder / "config.json").read_text())
        if self.check["origin"] != hash_of(root / "pieces/ids.json") or self.check["count"] != len(
            self.rows
        ):
            raise ValueError("用例と辞書の組が違います")
        self.labels, self.index, self.z, self.count = make_index(self.rows)
        self.codes = self.z[:, 1:]
        self.examples = {}
        for i, z in enumerate(self.codes):
            for k, j in enumerate(z):
                self.examples.setdefault(int(j), []).append(i)
        self.version = hash_of(self.folder / "config.json")

    def members(self, q):
        return tuple(self.index[k] for k in keys(q)[1:])

    def row_data(self, k):
        path = self.folder / STYLES[k] / "model.npz"
        if self.check["styles"][STYLES[k]] != hash_of(path):
            raise ValueError("用例の版が違います")
        with np.load(path) as z:
            return dict(z)


def summarize(bank, row):
    z = bank.codes
    b = row["box"]
    conf = np.broadcast_to(row["confidence"][:, None], z.shape)
    affinity = row["quality"].clip(0.1, 1.0)
    reliability = (0.20 + 0.80 * conf) * (0.43 + 0.57 * affinity)
    # Use the same weighting with and without an omitted occurrence.
    measure = np.concatenate([b, b * b, conf[..., None], affinity[..., None], row["desc"]], -1)
    count = len(bank.count)
    total = np.zeros((count, measure.shape[-1] + 1), np.float64)
    terms = np.concatenate((np.ones((*z.shape, 1)), measure), -1) * reliability[..., None]
    np.add.at(total, z, terms)

    def stats(v, n):
        normal = v[..., 1:] / v[..., :1].clip(min=0.001)
        mean = normal[..., :4]
        dev = np.sqrt((normal[..., 4:8] - mean**2).clip(min=0.0))
        return np.concatenate(
            (mean, dev, normal[..., 8:10], np.log1p(n)[..., None], normal[..., 10:]), -1
        ).astype(np.float32)

    full = stats(total, bank.count)
    omit = stats(total[z] - terms, bank.count[z] - 1)
    return full, omit


class Place(nn.Module):
    def __init__(self, features):
        super().__init__()
        self.register_buffer("mean", torch.zeros(features))
        self.register_buffer("spread", torch.ones(features))
        self.register_buffer("range", torch.tensor([[4.0, 8.0, 13.0, 8.0], [13.0, 8.0, 4.0, 8.0]]))
        self.share = nn.Sequential(
            nn.Linear(features, 96), nn.SiLU(), nn.Dropout(0.18), nn.Linear(96, 48), nn.SiLU()
        )
        self.fuse = nn.Sequential(
            nn.Linear(120, 128),
            nn.SiLU(),
            nn.Dropout(0.12),
            nn.Linear(128, 80),
            nn.SiLU(),
            nn.Linear(80, 16),
        )

    def forward(self, x, flags):
        y = ((x - self.mean) / self.spread).clamp(-4.0, 4.0)
        latent = self.share(y).flatten(1)
        z = self.fuse(torch.cat([latent, y[:, :, :11].flatten(1), flags], 1)).reshape(
            len(x), 2, 2, 4
        )
        mean = x[:, :, :4] + self.range * torch.tanh(0.65 * z[:, 0])
        scale = 0.65 + F.softplus(z[:, 1]) * (0.95 + x[:, :, 4:8] * 0.60)
        return mean, scale


def train(root, steps, batch, seed, cross=False):
    seed_all(seed)
    bank = Dictionary(root, cross)
    t = monotonic()
    order = (bank.count[bank.codes] > 1).all(1)
    folder = root / (vocabulary(cross) + "-arrange")
    folder.mkdir(exist_ok=True)
    corpus = []
    stored = {}
    for k, style in enumerate(STYLES):
        source = bank.row_data(k)
        full, x = summarize(bank, source)
        stored[style] = full
        flag = np.array([[q[0] == "⿱", k] for c, q, j in bank.rows], np.float32)
        y = source["box"]
        confidence = (0.35 + 0.65 * source["confidence"]) * (
            0.40 + 0.60 * source["quality"].mean(1)
        )
        corpus.append(tuple(a[order] for a in (x, flag, y, confidence)))
    np.savez_compressed(folder / "terms.npz", **stored)
    x, flags, y, q = [
        torch.tensor(np.concatenate(a), dtype=torch.float32) for a in zip(*corpus, strict=True)
    ]
    model = Place(x.shape[-1])
    model.mean.copy_(x.mean((0, 1)))
    model.spread.copy_(x.std((0, 1)).clamp(min=0.025))
    print(x.shape, "mean baseline MAE", float((x[:, :, :4] - y).abs().mean()), flush=True)
    ema = copy.deepcopy(model).eval().requires_grad_(False)
    opt = torch.optim.AdamW(model.parameters(), lr=0.0012, betas=(0.9, 0.981))
    for j in range(1, steps + 1):
        idx = torch.randint(len(x), (batch,))
        goal = y[idx]
        m, std = model(x[idx], flags[idx])
        d = (m - goal).abs()
        # Robust uncertainty. Large suspected segmentation errors are discounted.
        v = torch.log(std) + 2.2 * torch.log1p((d / std) ** 2 / 4) + 0.085 * d
        loss = (q[idx] * v.mean((1, 2))).mean()
        for g in opt.param_groups:
            g["lr"] = (
                0.0013 * min(1.0, j / 170) * (0.08 + 0.92 * np.cos(j / steps * np.pi / 2) ** 2)
            )
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
        opt.step()
        ema_update(ema, model, min(0.992, j / (j + 1)))
        if j % 500 == 0 or j == 1 or j == steps:
            print(
                j,
                float(loss.detach()),
                float(d.detach().mean()),
                round(monotonic() - t, 1),
                flush=True,
            )
    info = dict(
        features=x.shape[-1],
        train=len(x),
        steps=steps,
        batch=batch,
        seed=seed,
        source=bank.version,
        dictionary=hash_of(folder / "terms.npz"),
    )
    save_weights(ema, folder)
    (folder / "config.json").write_text(json.dumps(info, indent=1) + "\n")


class Arrange:
    def __init__(self, root, cross=False):
        self.bank = Dictionary(root, cross)
        d = root / (vocabulary(cross) + "-arrange")
        cfg = json.loads((d / "config.json").read_text())
        self.version = hash_of(d / "model.safetensors")
        if cfg["source"] != self.bank.version or cfg["dictionary"] != hash_of(d / "terms.npz"):
            raise ValueError("配置と部品辞書の組が違います")
        self.model = load_weights(Place(cfg["features"]), d / "model.safetensors", "cpu")
        with np.load(d / "terms.npz") as z:
            self.stored = dict(z)

    @torch.inference_mode()
    def plan(self, formulas, style):
        key = np.array([self.bank.members(q) for q in formulas])
        x = self.stored[style][key]
        flags = np.array([[q[0] == "⿱", STYLES.index(style)] for q in formulas], np.float32)
        mu, sd = self.model(torch.from_numpy(x), torch.from_numpy(flags))
        boxes = mu.numpy().clip(1.0, 127.0)
        boxes[:, :, 2:] = np.maximum(boxes[:, :, 2:], boxes[:, :, :2] + 3.0)
        return x[:, :, :4], boxes, sd.numpy()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--steps", type=int, default=5600)
    ap.add_argument("--batch", type=int, default=288)
    ap.add_argument("--seed", type=int, default=214981)
    separator_args(ap)
    train(**vars(ap.parse_args()))
