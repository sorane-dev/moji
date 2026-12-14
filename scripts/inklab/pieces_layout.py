"""Optical layout on parallel axes, in units of 1/128 em.

All statistics describe the isolated form or *other* training compounds in
the same role. No input feature is computed from the requested composition.
"""

import argparse
from collections import defaultdict
import copy
import json
from pathlib import Path
import time

import cv2
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from pieces_data import Pieces, STYLES
from pieces_seam import bounds, crop, roles, candidate, signature, build_priors
from blocks import ema_update, save_weights, load_weights, seed_all
from sources import ROOT

BASE = np.array([[5.0, 9.0, 51.0, 119.0], [49.0, 7.0, 123.0, 121.0]], np.float32)
SCALE = np.array([[4.0, 12.0, 18.0, 12.0], [18.0, 12.0, 4.0, 12.0]], np.float32)


def describe(a):
    b = bounds(a)
    im = crop(a, b)
    mask = (a >= 128).astype("int16")
    stat = [*(b / 128), float(a.mean() / 255), float(im.mean() / 255)]
    # Stroke transitions plus overhangs at eight heights in both directions.
    for arr in [mask, mask.T]:
        d = np.diff(np.pad(arr, ((0, 0), (1, 1))), axis=1)
        k = (d > 0).sum(1)
        run = np.nonzero(d < 0)[1] - np.nonzero(d > 0)[1]
        stat.extend(np.log1p(np.quantile(run, [0.1, 0.3, 0.5, 0.7, 0.9])))
        stat.extend([k.mean(), k.max(), np.std(k)])
        for y in [k / 8, arr.mean(1), arr.argmax(1) / 128.0, arr[:, ::-1].argmax(1) / 128.0]:
            stat.extend(y.reshape(8, 16).mean(1))
    coarse = cv2.resize(im, (8, 8), interpolation=cv2.INTER_AREA).ravel() / 255
    return np.r_[stat, coarse].astype("float32")


class Cases:
    def __init__(self, data, style):
        self.data = data
        self.style = style
        self.train = data.rows["train"]
        self.boxdata = np.load(data.folder / (STYLES[style] + "-boxes.npz"))
        self.box = self.boxdata["box"]
        self.coherent = self.boxdata["flags"]
        self.parts = np.load(data.folder / (STYLES[style] + "-parts.npy"), mmap_mode="r")
        self.cache = {}
        groups = defaultdict(list)
        for i, (_, q, _) in enumerate(self.train):
            for key in roles(q):
                groups[key].append(i)
        self.groups = {k: np.array(v) for k, v in groups.items()}
        self.stats = {}
        for k, idx in self.groups.items():
            z = self.box[idx, int(k[1])]
            self.stats[k] = (len(idx), z.sum(0), (z * z).sum(0))

    def raw(self, turn, ch):
        a = self.data.get(self.style, ch)[..., 0]
        return a.T if turn else a

    def evidence(self, q, exclude=None, isolated=False):
        prev = []
        turn = q[0] == "⿱"
        for side, k in enumerate(roles(q)):
            c = q[side + 1]
            if (turn, c) not in self.cache:
                self.cache[turn, c] = describe(self.raw(turn, c))
            n = 0
            if not isolated and k in self.groups:
                n, t, ss = self.stats[k]
                if exclude is not None:
                    n -= 1
                    z = self.box[exclude, side]
                    t = t - z
                    ss = ss - z * z
            if n:
                mu = t / n
                sd = np.sqrt(np.maximum(0.0, ss / n - mu**2))
            else:
                mu = BASE[side]
                sd = SCALE[side]
            prev.append((self.cache[turn, c], mu, sd, np.log1p(n)))
        return prev

    def features(self, rows, training=False, isolated=False):
        appearance = []
        context = []
        for i, (_, q, jp) in enumerate(rows):
            a, b = self.evidence(q, i if training else None, isolated)
            appearance.append(
                np.concatenate([a[0], b[0], [float(q[0] == "⿱"), float(self.style), float(jp)]])
            )
            context.append(np.concatenate([a[1], b[1], a[2], b[2], [a[3], b[3]]]))
        return np.asarray(appearance, np.float32), np.asarray(context, np.float32)

    def validation(self, rows):
        priors = build_priors(self.boxdata["desc"], self.box, self.train)
        boxes = []
        for c, q, _ in rows:
            turn = q[0] == "⿱"
            src = [self.raw(turn, r) for r in q[1:]]
            ref = [signature(crop(v, bounds(v))) for v in src]
            boxes.append(candidate(self.raw(turn, c), ref, [priors.get(k) for k in roles(q)])[0])
        return np.stack(boxes)


class Layout(nn.Module):
    def __init__(self, dim, h=192):
        super().__init__()
        self.register_buffer("mu", torch.zeros(dim))
        self.register_buffer("sd", torch.ones(dim))
        self.design = nn.Sequential(
            nn.Linear(dim, h), nn.SiLU(), nn.Dropout(0.14), nn.Linear(h, h), nn.SiLU()
        )
        self.merge = nn.Sequential(
            nn.Linear(h + 18, h),
            nn.SiLU(),
            nn.Dropout(0.11),
            nn.Linear(h, 96),
            nn.SiLU(),
            nn.Linear(96, 8),
        )
        self.register_buffer("base", torch.from_numpy(BASE))
        self.register_buffer("scale", torch.from_numpy(SCALE))

    def forward(self, x, context, drop=0.0):
        design = self.design(((x - self.mu) / self.sd).clamp(-4, 4))
        m = context[:, :8].reshape(-1, 2, 4)
        count = context[:, 16:]
        d = context[:, 8:16].reshape(-1, 2, 4)
        seen = count > 0
        if drop:
            seen = seen & (torch.rand_like(count) > drop)
        q = seen[..., None].float()
        w = q * torch.sigmoid(1.5 * count[..., None])
        prior = self.base + w * (m - self.base)
        aux = torch.cat(
            [
                ((m - self.base) / self.scale * q).flatten(1),
                ((d / self.scale - 1) * q).flatten(1),
                q[..., 0] * count / 3,
            ],
            1,
        )
        residual = self.merge(torch.cat([design, aux], 1)).view(-1, 2, 4)
        return prior + residual * self.scale


def stack(xs):
    return tuple(torch.from_numpy(np.concatenate(x)) for x in zip(*xs))


def load_layout(folder):
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(Layout(cfg["dim"]), folder / "model.safetensors", "cpu")


def train(a):
    seed_all(a.seed)
    idx = Pieces(a.root)
    folder = a.root / "pieces-layout"
    folder.mkdir(exist_ok=True, parents=True)
    tr, va = [], []
    for mode in range(2):
        cases = Cases(idx, mode)
        print("collecting features", mode)
        tr.append((*cases.features(cases.train, training=True), cases.box))
        rows = idx.rows["val"]
        va.append((*cases.features(rows), cases.validation(rows)))
    x, r, y = stack(tr)
    vx, vr, vy = stack(va)
    net = Layout(x.shape[1])
    net.mu.copy_(x.mean(0))
    net.sd.copy_(x.std(0).clamp_min(0.02))
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=0.02, foreach=True)
    t = time.time()
    best = 1.0e4
    cfg = dict(
        dim=x.shape[1],
        params=sum(p.numel() for p in net.parameters()),
        count=len(y),
        seed=a.seed,
        steps=a.steps,
        batch=a.batch,
        lr=a.lr,
    )
    (folder / "config.json").write_text(json.dumps(cfg, indent=1))
    print(
        cfg, "mean abs error of role averages", float((vr[:, :8].reshape_as(vy) - vy).abs().mean())
    )
    for step in range(1, a.steps + 1):
        pick = torch.randint(len(y), (a.batch,))
        pred = net(x[pick], r[pick], drop=0.21)
        loss = F.smooth_l1_loss(pred, y[pick], beta=2.0)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 3.0)
        for group in opt.param_groups:
            group["lr"] = float(
                a.lr * min(1.0, step / 200) * (0.1 + 0.9 * np.cos(step / a.steps * np.pi / 2) ** 2)
            )
        opt.step()
        ema_update(ema, net, min(0.992, step / (step + 1)))
        if step % 250 == 0 or step == a.steps or step == 1:
            with torch.no_grad():
                est = ema(vx, vr)
                mae = (est - vy).abs().mean().item()
                raw = (ema(vx, vr, drop=1) - vy).abs().mean().item()
                rec = dict(
                    step=step,
                    train=loss.item(),
                    validation=mae,
                    isolated=raw,
                    seconds=round(time.time() - t, 2),
                )
                if mae < best:
                    save_weights(ema, folder)
                    best = mae
                    (folder / "best.json").write_text(json.dumps(rec))
                print(rec)
                with (folder / "history.jsonl").open("a") as f:
                    print(json.dumps(rec), file=f)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--steps", type=int, default=6400)
    p.add_argument("--lr", type=float, default=0.002)
    p.add_argument("--batch", type=int, default=384)
    p.add_argument("--seed", type=int, default=88537)
    train(p.parse_args())
