"""Learn to predict a consensus of other impressions from just one.

There are no pristine punches. The supervised target is a weighted,
registered mean of neighbors sharing the text, jibo and aspect group.
"""

import argparse
import copy
import json
from pathlib import Path
import time

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import ema_update, load_weights, save_weights, seed_all
from sorts_data import ROOT, lookup, data


class Residual(nn.Module):
    def __init__(self, width, dilation):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Conv2d(width, width, 3, padding=dilation, dilation=dilation),
            nn.SiLU(),
            nn.Conv2d(width, width, 1),
        )

    def forward(self, x):
        return x + 0.5 * self.layers(x)


class Recurring(nn.Module):
    def __init__(self, width=32):
        super().__init__()
        self.decode = nn.Sequential(
            nn.PixelUnshuffle(2),
            nn.Conv2d(4, width, 3, padding=1),
            *[Residual(width, d) for d in (1, 2, 3, 1, 2, 1)],
            nn.Conv2d(width, 32, 3, padding=1),
            nn.SiLU(),
            nn.Conv2d(32, 8, 1),
            nn.PixelShuffle(2),
        )

    def forward(self, x):
        h = self.decode(x[:, None] * 3)
        # The second head predicts local mean absolute error to the proxy.
        output = x + h[:, 0] * 0.16
        dev = F.softplus(h[:, 1] - 2.0) * 0.12
        return output, dev


def repeats(root, n, split):
    x, y, ids, h = data(root, n, split, True)
    with np.load(root / f"repeats/{split}-{n}.npz") as a:
        sel = a["index"]
        assert a["key"].item() == lookup(root, True)["index_sha256"]
        assert np.array_equal(a["capture_id"], ids[sel])
        return x[sel], a["avg"], y[sel], ids[sel], h[sel]


def observations(root):
    sections = []
    # Split into 64x64 patches with a half-height stride so that the joint
    # in a ligature is also represented in the training population.
    for n in [1, 2, 3]:
        img, ref, *_ = repeats(root, n, "train")
        for j in range(0, img.shape[1] - 63, 32):
            sections.append(np.stack([img[:, j : j + 64], ref[:, j : j + 64]], 1))
    return torch.from_numpy(np.concatenate(sections))


def patch(x):
    b = x.size(0)
    col, row = torch.randint(0, 17, (2,)).tolist()
    z = x[:, :, row : row + 48, col : col + 48].float() / 255.0
    obs = z[:, 0]
    mean = z[:, 1]
    corrupt = torch.rand(b, 1, 1) < 0.29
    # Partial fading and small areas of damage. No clean target supplied.
    g = torch.rand(b, 1, 7, 7)
    gap = F.interpolate(g, (48, 48), mode="bilinear", align_corners=False)[:, 0]
    alt = obs * (0.72 + 0.53 * torch.rand(b, 1, 1)) * (gap * 4.5).clamp(max=1.0)
    alt = (alt + torch.randn_like(alt) * 0.019).clamp(0.0, 1.0)
    return torch.where(corrupt, alt, obs), mean


def objective(target, p, d):
    # Regularize the image gradient as well as gray value. Detach the error
    # before estimating its scale, never use it to hide the ink objective.
    e = p - target
    loss = e.square().mean() + 0.040 * e.abs().mean()
    edges = sum((e.diff(dim=t)).square().mean() for t in (-2, -1))
    risk = (d - e.detach().abs()).square().mean()
    return loss + edges * 0.09 + risk * 0.14


def load(root=ROOT):
    folder = root / "recurring"
    c = json.loads((folder / "config.json").read_text())
    return load_weights(Recurring(c["width"]), folder / "model.safetensors", "cpu")


@torch.inference_mode()
def clean(net, im, batch=32):
    if im.dtype != np.uint8 or im.ndim != 3:
        raise ValueError("8-bit collection expected")
    pixels = []
    risk = []
    for x in torch.as_tensor(im).split(batch):
        v, d = net(x.float() / 255.0)
        pixels.append((255 * v.clamp(0.0, 1.0)).round().byte().numpy())
        risk.append(d.numpy())
    return np.concatenate(pixels), np.concatenate(risk)


def train(a):
    seed_all(a.seed)
    dest = a.out or a.root / "recurring"
    dest.mkdir(parents=True, exist_ok=True)
    train = observations(a.root)
    validation = [repeats(a.root, n, "val")[:2] for n in (2, 3)]
    model = Recurring(a.width).to(memory_format=torch.channels_last)
    ema = copy.deepcopy(model).eval().requires_grad_(False)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.015, betas=(0.9, 0.98))
    info = dict(
        seed=a.seed,
        width=a.width,
        key=lookup(a.root, True)["index_sha256"],
        steps=a.steps,
        batch=a.batch,
        lr=a.lr,
        patches=len(train),
        parameters=sum(p.numel() for p in model.parameters()),
    )
    start = 0
    best = 99.0
    path = dest / "resume.pt"
    if a.resume and path.is_file():
        ck = torch.load(path, map_location="cpu", weights_only=True)
        if ck["info"] != info:
            raise ValueError("use the same training parameters")
        start = ck["step"]
        model.load_state_dict(ck["model"])
        opt.load_state_dict(ck["opt"])
        ema.load_state_dict(ck["ema"])
        torch.set_rng_state(ck["rng"])
        best = ck["best"]
    (dest / "config.json").write_text(json.dumps(info, indent=1) + "\n")
    print(info, "resume", start, flush=True)
    t = time.monotonic()
    for step in range(start + 1, a.steps + 1):
        for g in opt.param_groups:
            g["lr"] = float(
                a.lr
                * min(1, step / 200.0)
                * (0.18 + 0.82 * np.cos(step * np.pi * 0.5 / a.steps) ** 2)
            )
        obs, mean = patch(train[torch.randint(len(train), (a.batch,))])
        pred, dev = model(obs)
        loss = objective(mean, pred, dev)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 0.10)
        opt.step()
        if step % 3 == 0:
            ema_update(ema, model, min(0.964, 1 - 4 / (step + 5)))
        if step in (1, 25, 100) or step % 200 == 0:
            print(step, float(loss.detach()), round(time.monotonic() - t, 2), flush=True)
        if step % a.check == 0 or step == a.steps:
            scores = []
            for x, y in validation:
                p, _ = clean(ema, x)
                scores.append(float(np.mean(np.square(p.astype(float) - y)) ** 0.5))
            v = float(np.mean(scores))
            outcome = dict(step=step, rmse=v, by_length=scores)
            if v < best:
                best = v
                save_weights(ema, dest)
                (dest / "best.json").write_text(json.dumps(outcome))
            with (dest / "history.jsonl").open("a") as f:
                print(json.dumps(outcome), file=f)
            tmp = dest / "resume.tmp"
            torch.save(
                dict(
                    info=info,
                    step=step,
                    best=best,
                    rng=torch.get_rng_state(),
                    model=model.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                ),
                tmp,
            )
            tmp.replace(path)
            print(outcome, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--steps", type=int, default=7200)
    p.add_argument("--width", type=int, default=32)
    p.add_argument("--batch", type=int, default=24)
    p.add_argument("--check", type=int, default=600)
    p.add_argument("--seed", type=int, default=438493)
    p.add_argument("--lr", type=float, default=0.0011)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
