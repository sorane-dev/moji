"""Estimate four native coverage values and their uncertainties per edge pixel."""

import argparse
import time
from pathlib import Path

import numpy as np
import torch
from comparison import read
from fidelity import Master
from highres import IPAMJ
from metrics import save_json
from phase import record
from prepare import digest
from raster_proxy import master
from scale_data import teach
from torch import nn
from torch.nn import functional as F

WIDTH = 9


def features(ink):
    if ink.shape[1:] != (256, 256) or ink.dtype != np.uint8:
        raise ValueError("expected native 256px ink")
    pos = np.where((ink != 0) & (ink != 255))
    padded = np.pad(ink, ((0, 0), (WIDTH // 2, WIDTH // 2), (WIDTH // 2, WIDTH // 2)))
    windows = np.lib.stride_tricks.sliding_window_view(
        padded, (WIDTH, WIDTH), axis=(1, 2)
    )
    return windows[pos], pos


def cells(high):
    n, h, w = high.shape
    if (h, w) != (512, 512):
        raise ValueError("expected double-size target")
    return high.reshape(n, 256, 2, 256, 2).transpose(0, 1, 3, 2, 4)


def examples(rows, cap):
    rng = np.random.default_rng(555133)
    xx = []
    yy = []
    for j in range(0, len(rows), 32):
        ref = Master(IPAMJ, rows[j : j + 32])
        obs = ref.images(256)
        truth = teach(ref, 512)
        data, pos = features(obs)
        y = cells(truth)[pos].reshape(-1, 4)
        if cap:
            # Give the occupied and empty sides of a contour equal treatment.
            uncertain = np.min(np.abs(y - 127.5), axis=1) < 24
            key = rng.exponential(size=len(y)) / (1.0 + uncertain * 2.0)
            order = np.lexsort((key, pos[0]))
            offsets = np.r_[0, np.cumsum(np.bincount(pos[0]))]
            sample = order[np.arange(len(y)) < offsets[pos[0][order]] + cap]
            data = data[sample]
            y = y[sample]
        xx.append(data)
        yy.append(y)
    return torch.from_numpy(np.concatenate(xx)), torch.from_numpy(np.concatenate(yy))


class Detail(nn.Module):
    def __init__(self, width=128):
        super().__init__()
        self.mlp = nn.Sequential(
            nn.Linear(WIDTH * WIDTH * 2, width),
            nn.SiLU(),
            nn.Linear(width, width),
            nn.SiLU(),
            nn.Linear(width, 64),
            nn.SiLU(),
            nn.Linear(64, 8),
        )

    def forward(self, x):
        x = x.flatten(1).float() / 255.0
        y = self.mlp(torch.cat([x - 0.5, x * (1.0 - x) * 2], 1))
        center = x[:, WIDTH * WIDTH // 2][:, None]
        delta = y[:, :4]
        mean = center + delta - delta.mean(dim=1, keepdim=True)
        return mean.clamp(0.0, 1.0), F.softplus(y[:, 4:] - 4.0) + 0.001


def loss(mean, width, y):
    target = y.float() / 255.0
    dev = F.smooth_l1_loss(mean, target, reduction="none", beta=0.01)
    variation = dev / width + width.log()
    match = F.binary_cross_entropy_with_logits((mean - 0.5) / width, (y >= 128).float())
    return 40.0 * dev.mean() + 0.04 * variation.mean() + match


@torch.inference_mode()
def statistics(net, validation):
    data, truth = validation
    mean, width = (
        torch.cat(a)
        for a in zip(*(net(chunk) for chunk in data.split(4096)), strict=True)
    )
    distance = torch.abs(mean * 255.0 - truth)
    return {
        "mae": float(distance.mean()),
        "crossings": int(((mean >= 0.5) != (truth >= 128)).sum()),
        "bce": float(
            F.binary_cross_entropy_with_logits(
                (mean - 0.5) / width, (truth >= 128).float()
            )
        ),
        "n": len(data),
    }


def load(root):
    path = root / "scale/detail512.npz"
    recipe = read(path.with_suffix(".json"))
    if recipe["model"] != digest(path) or recipe["patch"] != WIDTH:
        raise ValueError("changed 512px predictor")
    model = Detail(recipe["width"])
    with np.load(path, allow_pickle=False) as f:
        model.load_state_dict({k: torch.from_numpy(v) for k, v in f.items()})
    return model.eval()


@torch.inference_mode()
def forecast(net, raw, return_ink=False):
    blocks = []
    for i in range(0, len(raw), 24):
        view = raw[i : i + 24]
        patches, pos = features(view)
        base = np.tile(view[:, :, :, None, None], (1, 1, 1, 2, 2))
        if not return_ink:
            base = np.where(base >= 128, np.float32(15), np.float32(-15))
        if len(patches):
            estimates = []
            for chunk in torch.from_numpy(patches).split(8192):
                mean, width = net(chunk)
                codes = (
                    (mean * 255.0).round().byte()
                    if return_ink
                    else ((mean - 0.5) / width).clip(-15, 15)
                )
                estimates.append(codes.reshape(-1, 2, 2))
            base[pos] = torch.cat(estimates).numpy()
        blocks.append(base.transpose(0, 1, 3, 2, 4).reshape(-1, 512, 512))
    return np.concatenate(blocks)


def train(root, count, steps, width, threads):
    path = root / "scale/detail512.npz"
    path.parent.mkdir(exist_ok=True, parents=True)
    if path.exists():
        raise FileExistsError(path)
    if not 0 < count <= read(root / "phase24.json")["count"]:
        raise ValueError("overlap with calibration set")
    torch.set_num_threads(threads)
    torch.manual_seed(87938)
    started = time.monotonic()
    data, y = examples(master(root, "train")[:count], 320)
    valid = examples(master(root, "validation")[:96], None)
    print("samples", len(data), round(time.monotonic() - started, 2), flush=True)
    model = Detail(width)
    opt = torch.optim.AdamW(model.parameters(), lr=0.0025)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps, eta_min=0.00008)
    history = []
    best = float("inf")
    for epoch in range(1, steps + 1):
        t = time.monotonic()
        model.train()
        for idx in torch.randperm(len(data)).split(2048):
            mean, sigma = model(data.index_select(0, idx))
            objective = loss(mean, sigma, y.index_select(0, idx))
            opt.zero_grad(set_to_none=True)
            objective.backward()
            opt.step()
        schedule.step()
        model.eval()
        val = statistics(model, valid)
        score = val["mae"] + 100 * val["bce"]
        if score < best:
            best = score
            chosen = epoch
            record(path, model)
        history.append(
            {"epoch": epoch, "seconds": round(time.monotonic() - t, 2), **val}
        )
        print(history[-1], flush=True)
    save_json(
        path.with_suffix(".json"),
        {
            "history": history,
            "model": digest(path),
            "width": width,
            "patch": WIDTH,
            "training": digest(root / "train/manifest.json"),
            "validation": digest(root / "validation/manifest.json"),
            "glyphs": count,
            "examples": len(data),
            "chosen": chosen,
            "seconds": time.monotonic() - started,
            "threads": threads,
        },
    )
    replay = statistics(load(root), valid)
    if replay["crossings"] != history[chosen - 1]["crossings"]:
        raise ValueError("unstable detail checkpoint")
    print("selected", chosen, replay, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--count", type=int, default=8192)
    p.add_argument("--epochs", type=int, default=32)
    p.add_argument("--width", type=int, default=128)
    p.add_argument("--threads", type=int, default=2)
    a = p.parse_args()
    train(a.root, a.count, a.epochs, a.width, a.threads)
