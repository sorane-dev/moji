"""Closed 92-way spelling diagnostic kept out of all generator losses.

Train only on real kana in the 40 training fonts. A font-family split
selects the reader; two independent IPAex fonts are never used for training.
"""

import argparse
import copy
import json
import math
from pathlib import Path
import time

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import seed_all, save_weights, load_weights, ema_update
from kana_data import HIRA, KATA, index, read, positions, PANEL, QUERY
from kana_rules import weights
from sources import ROOT, hash_of

SPELL = HIRA + KATA


class KanaReader(nn.Module):
    def __init__(self):
        super().__init__()
        blocks = []
        ch = 1
        for d, s in [(18, 2), (28, 1), (40, 2), (56, 1), (88, 2), (112, 2)]:
            blocks.extend([nn.Conv2d(ch, d, 3, s, 1, bias=False), nn.BatchNorm2d(d), nn.SiLU()])
            ch = d
        self.trunk = nn.Sequential(*blocks)
        self.head = nn.Sequential(
            nn.Flatten(),
            nn.Dropout(0.23),
            nn.Linear(ch * 3 * 3, 192),
            nn.LayerNorm(192),
            nn.SiLU(),
            nn.Dropout(0.08),
            nn.Linear(192, len(SPELL)),
        )

    def forward(self, x):
        return self.head(self.trunk((x - 0.17) * 2.5))


def collapse(x):
    v = torch.as_tensor(np.ascontiguousarray(x), dtype=torch.float32).unsqueeze(1) / 255
    return F.interpolate(v, size=48, mode="area").contiguous(memory_format=torch.channels_last)


def distort(x):
    n = len(x)
    noise = torch.randn(n, 2, 3) * torch.tensor([[0.097, 0.070, 0.069], [0.048, 0.09, 0.069]])
    noise += torch.eye(2, 3)
    grid = F.affine_grid(noise, x.shape, align_corners=False)
    elastic = torch.randn(n, 2, 4, 4) * 0.033
    field = F.interpolate(elastic, size=x.shape[-2:], mode="bilinear", align_corners=False)
    ink = F.grid_sample(x, grid + field.permute(0, 2, 3, 1), align_corners=False)
    direction = torch.where(torch.rand(n, 1, 1, 1) < 0.60, 1.0, -1.0)
    v = F.max_pool2d(direction * ink, 3, 1, 1) * direction
    m = 0.67 * torch.rand(n, 1, 1, 1).square()
    return (
        (torch.lerp(ink, v, m) + 0.025 * torch.randn_like(ink))
        .clamp(0.0, 1.0)
        .contiguous(memory_format=torch.channels_last)
    )


@torch.inference_mode()
def spelling(net, x):
    ink = collapse(x)
    score = torch.cat([net(b) for b in ink.split(64)])
    return np.asarray(list(SPELL))[score.argmax(1).numpy()]


def load(root):
    path = root / "kana-reader"
    cfg = json.loads((path / "config.json").read_text())
    if cfg["labels"] != SPELL:
        raise ValueError("reader alphabet mismatch")
    return load_weights(KanaReader(), path / "model.safetensors", "cpu").to(
        memory_format=torch.channels_last
    )


def train(root, seed=115504, steps=6800, batch=48, resume=False):
    seed_all(seed)
    save = root / "kana-reader"
    save.mkdir(exist_ok=True)
    data = read(root)
    train = data[positions("train")[:, None], index(SPELL)]
    dev = data[positions("val")[:, None], index(SPELL)]
    real = collapse(train.reshape(-1, 128, 128)).view(*train.shape[:2], 1, 48, 48)
    weight = torch.tensor(weights(PANEL["train"]), dtype=torch.float32)
    net = KanaReader().to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(net.parameters(), lr=0.002, weight_decay=0.018)
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    cfg = dict(
        labels=SPELL,
        steps=steps,
        seed=seed,
        batch=batch,
        fonts=PANEL["train"],
        valid=PANEL["val"],
        params=sum(p.numel() for p in net.parameters()),
    )
    state = save / "resume.pt"
    best = -1.0
    offset = 0
    if resume and state.exists():
        snap = torch.load(state, weights_only=True, map_location="cpu")
        assert snap["cfg"] == cfg
        net.load_state_dict(snap["net"])
        ema.load_state_dict(snap["ema"])
        opt.load_state_dict(snap["opt"])
        torch.set_rng_state(snap["rng"])
        offset, best = snap["step"], snap["best"]
    print(cfg["params"], "from", offset, flush=True)
    now = time.monotonic()
    target = np.array(list(SPELL))
    for j in range(offset + 1, steps + 1):
        font = torch.multinomial(weight, batch, replacement=True)
        y = torch.randint(len(SPELL), (batch,))
        x = distort(real[font, y])
        pred = net(x)
        value = F.cross_entropy(pred, y, label_smoothing=0.035)
        opt.zero_grad(set_to_none=True)
        value.backward()
        opt.param_groups[0]["lr"] = 0.00014 + 0.0025 * 0.5 * (1 + math.cos(j / steps * math.pi))
        opt.step()
        if j % 3 == 0:
            ema_update(ema, net, min(0.975, 1 - 5.0 / (j + 6)))
            for v, w in zip(ema.buffers(), net.buffers(), strict=True):
                v.copy_(w)
        if j % 400 == 0 or j in (1, 100, steps):
            zz = spelling(ema, dev.reshape(-1, 128, 128)).reshape(len(dev), -1)
            acc = (zz == target).mean(1)
            print(j, float(value.detach()), acc, round(time.monotonic() - now, 1), flush=True)
            if float(acc.mean()) > best:
                best = float(acc.mean())
                save_weights(ema, save)
                (save / "config.json").write_text(
                    json.dumps(dict(**cfg, step=j, best=best), ensure_ascii=False, indent=1) + "\n"
                )
            tmp = state.with_suffix(".tmp")
            torch.save(
                dict(
                    cfg=cfg,
                    step=j,
                    net=net.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                    rng=torch.get_rng_state(),
                    best=best,
                ),
                tmp,
            )
            tmp.replace(state)
    reader = load(root)
    print("frozen", best, hash_of(save / "model.safetensors"), flush=True)
    result = {}
    for key in ("val", "test", "extra", "final"):
        rows = positions(key)
        guides = data[rows[:, None], index(SPELL)]
        guess = spelling(reader, guides.reshape(-1, 128, 128)).reshape(len(rows), -1)
        good = guess == target
        result[key] = dict(
            accuracy=float(good.mean()),
            query=float(good[:, np.isin(target, list(QUERY))].mean()),
            guesses=guess.tolist(),
        )
        print(key, result[key]["accuracy"], result[key]["query"], flush=True)
    (save / "audit.json").write_text(json.dumps(result, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--steps", type=int, default=6800)
    ap.add_argument("--resume", action="store_true")
    train(**vars(ap.parse_args()))
