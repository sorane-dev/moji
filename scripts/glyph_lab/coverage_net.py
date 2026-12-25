"""Learn the missing 256px antialiasing pattern before contour inference.

For an editor image one or four subpixels are observed per 128px cell.
The network estimates a residual at the four FreeType subpixel positions.
Targets at 128 and 256 are rendered independently from the same outline.
"""

import argparse
import copy
import time
from pathlib import Path

import numpy as np
import torch
from comparison import read
from metrics import save_json
from prepare import digest, split
from restore import FORMATS, inputs
from torch import nn
from torch.nn import functional as F


class Enhance(nn.Module):
    def __init__(self, side):
        super().__init__()
        if side not in (128, 256):
            raise ValueError("unexpected resolution")
        self.scale = side // 128
        self.gain = 0.25 if side == 256 else 1.0
        self.body = nn.Sequential(
            nn.PixelUnshuffle(self.scale),
            nn.Conv2d(self.scale**2, 24, 3, padding=1),
            nn.SiLU(),
            *[
                layer
                for _ in range(4)
                for layer in (nn.Conv2d(24, 24, 3, padding=1), nn.SiLU())
            ],
            nn.Conv2d(24, 4, 3, padding=1),
            nn.PixelShuffle(2),
        )

    def forward(self, x):
        delta = self.body(x - 0.5)
        base = (
            F.interpolate(x, scale_factor=2, mode="nearest") if self.scale == 1 else x
        )
        return base + delta * self.gain


def patch(data, idx, y, x, side, scale):
    slices = [
        data[i, j * scale : (j + side) * scale, k * scale : (k + side) * scale]
        for i, j, k in zip(idx, y, x, strict=True)
    ]
    if not slices or slices[0].shape != (side * scale, side * scale):
        raise ValueError("bad coverage crop")
    return torch.from_numpy(np.stack(slices)[:, None]).float() / 255.0


@torch.inference_mode()
def predict(net, src, flips=False):
    result = np.empty((len(src), 256, 256), np.uint8)
    transforms = ((), (2,), (3,), (2, 3)) if flips else ((),)
    for i in range(0, len(src), 8):
        a = torch.from_numpy(src[i : i + 8].copy()[:, None]).float() / 255.0
        predictions = [net(a.flip(axes)).flip(axes) for axes in transforms]
        prob = sum(predictions) / len(predictions)
        out = torch.clamp(torch.round(255.0 * prob), 0, 255).byte().numpy()[:, 0]
        result[i : i + 8] = out
    return result


def train(root, mode, n, steps, threads):
    torch.manual_seed(133)
    torch.set_num_threads(threads)
    start = time.monotonic()
    rows, src, master, sig = inputs(root, "train", mode, n)
    if n != len(rows) or any(split(r["radical"]) != "train" for r in rows):
        raise ValueError("bad training data")
    y128 = master.images(128)
    y256 = master.images(256)
    _, valid, check, val_sig = inputs(root, "validation", mode, 96)
    target = check.images(256)
    path = root / f"coverage-{mode}.npz"
    if path.exists():
        raise ValueError("choose a new experiment root for retraining")
    model = Enhance(FORMATS[mode][0]).to(memory_format=torch.channels_last)
    ema = copy.deepcopy(model).eval().requires_grad_(False)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.002)
    decay = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=steps, eta_min=0.00015
    )
    rng = np.random.default_rng(133)
    best = float("inf")
    log = []
    batch, side = 16, 36
    for step in range(1, steps + 1):
        ids = rng.integers(0, len(rows), batch)
        y, x = rng.integers(0, 129 - side, (2, batch))
        args = (ids, y, x, side)
        input_tile = patch(src, *args, model.scale)
        out = model(input_tile)
        error = (out - patch(y256, *args, 2)) / model.gain
        low = (F.avg_pool2d(out, 2) - patch(y128, *args, 1)) / model.gain
        # Additional weight on partial coverage while keeping solid ink stable.
        loss = (
            error.square().mean()
            + 0.10 * error.abs().mean()
            + 0.35 * low.square().mean()
        )
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(
            model.parameters(), max_norm=1.0, error_if_nonfinite=True
        )
        optimizer.step()
        decay.step()
        with torch.no_grad():
            for p, t in zip(model.parameters(), ema.parameters(), strict=True):
                t.lerp_(p, max(0.015, 2 / (step + 1)))
        if step in (1, 100) or step % 1000 == 0 or step == steps:
            pred = predict(ema, valid)
            mae = float(np.abs(pred.astype(np.int16) - target).mean())
            stats = {
                "step": step,
                "seconds": round(time.monotonic() - start, 2),
                "loss": loss.item(),
                "mae": mae,
            }
            log.append(stats)
            print(mode, stats, flush=True)
            if mae < best:
                best, chosen = mae, step
                np.savez(path, **{k: v.numpy() for k, v in ema.state_dict().items()})
    save_json(
        path.with_suffix(".json"),
        {
            "mode": mode,
            "sha256": digest(path),
            "chosen": chosen,
            "validation": val_sig,
            "training": sig,
            "count": n,
            "torch": str(torch.__version__),
            "threads": threads,
            "log": log,
        },
    )


def enhance(root, mode, src, flips=False):
    path = root / f"coverage-{mode}.npz"
    meta = read(path.with_suffix(".json"))
    side = FORMATS[mode][0]
    if (
        digest(path) != meta["sha256"]
        or meta["mode"] != mode
        or src.dtype != np.uint8
        or src.shape[1:] != (side, side)
        or meta["training"] != digest(root / "train/manifest.json")
        or meta["validation"] != digest(root / "validation/manifest.json")
    ):
        raise ValueError("different input format or restoration family")
    model = Enhance(side)
    with np.load(path, allow_pickle=False) as params:
        model.load_state_dict({k: torch.from_numpy(a) for k, a in params.items()})
    return predict(model.to(memory_format=torch.channels_last).eval(), src, flips)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("mode", choices=FORMATS)
    p.add_argument("--count", type=int, default=8192)
    p.add_argument("--steps", type=int, default=12000)
    p.add_argument("--threads", type=int, default=2)
    a = p.parse_args()
    train(a.root, a.mode, a.count, a.steps, a.threads)
