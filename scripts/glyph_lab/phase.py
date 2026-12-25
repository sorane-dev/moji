"""Learn small-size coverage residuals using a locally shared convolution.

The 256 -> 24 or 48 downsampler has exactly three sampling phases on each
axis. Each phase has its own linear readout, sharing a local edge encoder.
Only patches near a threshold crossing are evaluated.
"""

import argparse
import time
from pathlib import Path

import numpy as np
import torch
from comparison import read
from fidelity import Master
from highres import IPAMJ
from metrics import save_json
from prepare import digest
from quality import aggregate, metrics
from raster_proxy import WIDTH, area, master
from torch import nn
from torch.nn import functional as F


def patches(raw, s, band):
    if s not in WIDTH or raw.dtype != np.uint8 or raw.shape[1:] != (256, 256):
        raise ValueError("expected 256px coverage and output size 24 or 48")
    estimate = area(raw, s)
    idx = np.where((estimate >= 128 - band) & (estimate < 128 + band))
    n, y, x = idx
    w = WIDTH[s] + (2 if s == 48 else 0)
    yy, xx = np.rint((np.array([y, x]) + 0.5) * (256 / s)).astype(int)
    pad = np.pad(raw, ((0, 0), (w // 2, w // 2), (w // 2, w // 2)))
    view = np.lib.stride_tricks.sliding_window_view(pad, (w, w), axis=(1, 2))
    grids = view[n, yy, xx]
    phase = (y % 3) * 3 + x % 3
    return (grids, phase, estimate[idx]), idx, estimate


class Coverage(nn.Module):
    def __init__(self, size, width=12, depth=2):
        super().__init__()
        side = WIDTH[size] + (2 if size == 48 else 0)
        layers = []
        channels = 2
        for k in range(depth):
            layers.extend(
                (nn.Conv2d(channels, width, 3, padding=int(k >= 2)), nn.ReLU())
            )
            channels = width
        self.encoder = nn.Sequential(*layers)
        self.head = nn.Linear(width * (side - 4) ** 2, 9)
        if depth < 2:
            raise ValueError("need two valid convolutions")

    def forward(self, raw, phase, area_value):
        ink = raw.float() / 255.0 - 0.5
        # Separate the size of the fractional coverage from its polarity.
        inputs = torch.stack((ink, 0.5 - ink.abs()), dim=-1).permute(0, 3, 1, 2)
        encode = self.encoder(inputs).permute(0, 2, 3, 1).flatten(1)
        correction = self.head(encode).gather(1, phase[:, None]).squeeze(-1)
        return area_value.float() + 4.0 * correction


def tensor(data):
    return tuple(torch.from_numpy(np.ascontiguousarray(x)) for x in data)


@torch.inference_mode()
def forward(model, features, batch=1024):
    if len(features[0]) == 0:
        return np.empty(0, np.float32)
    items = tensor(features)
    return torch.cat(
        [
            model(*(x[j : j + batch] for x in items))
            for j in range(0, len(items[0]), batch)
        ]
    ).numpy()


def predict(model, raw, s, band=24):
    out = []
    for j in range(0, len(raw), 128):
        inputs, idx, values = patches(raw[j : j + 128], s, band)
        result = values.astype(np.float32)
        result[idx] = forward(model, inputs)
        out.append(result)
    return np.concatenate(out)


def load(path, s):
    meta = read(path.with_suffix(".json"))
    if meta["size"] != s or meta["model"] != digest(path):
        raise ValueError("unexpected phase checkpoint")
    model = Coverage(s, meta["width"], meta["depth"])
    with np.load(path, allow_pickle=False) as values:
        model.load_state_dict({k: torch.from_numpy(v) for k, v in values.items()})
    return model.to(memory_format=torch.channels_last).eval()


def sample(root, s, count):
    rows = master(root, "train")
    if count > len(rows) or count < 1:
        raise ValueError("invalid training sample")
    sets = []
    for j in range(0, count, 128):
        teacher = Master(IPAMJ, rows[j : min(j + 128, count)])
        inputs, idx, _ = patches(teacher.images(256), s, 16 if s == 24 else 12)
        sets.append((*inputs, teacher.images(s)[idx]))
    return tensor([np.concatenate(group) for group in zip(*sets, strict=True)])


def record(path, model):
    np.savez(
        path, **{k: v.detach().cpu().numpy() for k, v in model.state_dict().items()}
    )


def validate(model, ref, test):
    inputs, idx, initial = test
    prob = forward(model, inputs)
    output = initial.copy()
    output[idx] = np.clip(np.rint(prob), 0, 255).astype(np.uint8)
    rmse = float(np.sqrt(np.mean((prob - ref[idx]) ** 2)))
    error = int(np.count_nonzero((prob >= 127.5) != (ref[idx] >= 128)))
    stat = aggregate([metrics(y, x) for x, y in zip(output, ref, strict=True)])
    return {"rmse": rmse, "errors": error, "metrics": stat}


def train(root, path, s, count, epochs, width, depth, threads):
    torch.manual_seed(133)
    torch.set_num_threads(threads)
    start = time.monotonic()
    data = sample(root, s, count)
    n = len(data[0])
    check = Master(IPAMJ, master(root, "validation"))
    valid = patches(check.images(256), s, 24)
    ref = check.images(s)
    arch = Coverage(s, width, depth).to(memory_format=torch.channels_last)
    optim = torch.optim.AdamW(arch.parameters(), lr=0.0025)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optim, epochs, eta_min=0.0001)
    best = None
    history = []
    print("samples", n, "seconds", round(time.monotonic() - start, 2), flush=True)
    for epoch in range(1, epochs + 1):
        arch.train()
        t = time.monotonic()
        for order in torch.randperm(n).split(512):
            ink, phase, base, y = [a.index_select(0, order) for a in data]
            target = y.float()
            value = arch(ink, phase, base)
            loss = F.smooth_l1_loss(
                value, target, beta=2.5
            ) + 0.5 * F.binary_cross_entropy_with_logits(
                (value - 127.5) / 1.5, (target >= 128).float()
            )
            optim.zero_grad(set_to_none=True)
            loss.backward()
            optim.step()
        schedule.step()
        arch.eval()
        stats = validate(arch, ref, valid)
        summary = {"epoch": epoch, "seconds": time.monotonic() - t, **stats}
        history.append(summary)
        print(
            epoch,
            round(summary["seconds"], 2),
            round(stats["rmse"], 4),
            stats["errors"],
            stats["metrics"]["changed"],
            stats["metrics"]["lost"],
            flush=True,
        )
        key = stats["rmse"]
        if best is None or key < best:
            best = key
            chosen = epoch
            record(path, arch)
    save_json(
        path.with_suffix(".json"),
        {
            "model": digest(path),
            "count": count,
            "size": s,
            "width": width,
            "depth": depth,
            "torch": str(torch.__version__),
            "threads": threads,
            "selected": chosen,
            "examples": n,
            "training": digest(root / "train/manifest.json"),
            "validation": digest(root / "validation/manifest.json"),
            "history": history,
            "elapsed": time.monotonic() - start,
        },
    )
    check = validate(load(path, s), ref, valid)
    if (
        check["errors"] != history[chosen - 1]["errors"]
        or abs(check["rmse"] - best) > 1e-5
    ):
        raise ValueError("phase checkpoint did not reproduce")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("path", type=Path)
    p.add_argument("size", type=int, choices=[24, 48])
    p.add_argument("--count", type=int, default=24576)
    p.add_argument("--epochs", type=int, default=30)
    p.add_argument("--width", type=int, default=12)
    p.add_argument("--depth", type=int, default=2)
    p.add_argument("--threads", type=int, default=3)
    a = p.parse_args()
    train(a.root, a.path, a.size, a.count, a.epochs, a.width, a.depth, a.threads)
