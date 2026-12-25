"""Joint restoration from editor and FreeType rasters, preserving observed ink.

Every input is a single plane. The two target grids and their decision
boundaries have separate supervision. An observed 128px FreeType plane is
also a hard constraint during tracing, even if the inferred 256px mask differs.
"""

import argparse
import copy
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from coverage_net import patch
from fidelity import Master
from highres import IPAMJ, images
from metrics import save_json
from phase import record
from prepare import digest, split
from restore import FORMATS
from torch import nn
from torch.nn import functional as F

MODES = ("editor256", "editor128", "ft128")


class Restore(nn.Module):
    def __init__(self, width=40, depth=4):
        super().__init__()
        self.first = nn.Conv2d(11, width, 3, padding=1)
        self.blocks = nn.ModuleList(
            nn.Sequential(
                nn.Conv2d(width, width, 3, padding=1),
                nn.SiLU(),
                nn.Conv2d(width, width, 3, padding=1),
            )
            for _ in range(depth)
        )
        self.final = nn.Conv2d(width, 10, 3, padding=1)

    def forward(self, tile, mode):
        if mode not in MODES:
            raise ValueError("unknown input renderer")
        if mode == "editor256":
            base = F.pixel_unshuffle(tile, 2)
        else:
            base = tile.expand(-1, 4, -1, -1)
        code = base.new_zeros((len(tile), 3, *base.shape[2:]))
        code[:, MODES.index(mode)] = 1.0
        a = torch.cat((base - 0.5, 4 * base * (1 - base), code), 1)
        x = F.silu(self.first(a))
        for layer in self.blocks:
            x = x + 0.3 * layer(x)
        z = self.final(F.silu(x))
        gain = 0.20 if mode == "editor256" else 0.8
        detail = F.pixel_shuffle(base + gain * z[:, :4], 2)
        high = F.pixel_shuffle(z[:, 4:8], 2) + 15.0 * (detail - 0.5)
        low = F.avg_pool2d(detail, 2) + 0.10 * z[:, 8:9]
        logits = 18.0 * (low - 0.5) + z[:, 9:10]
        return detail, high, low, logits


def objective(prediction, y256, y128, mode):
    a, b, c, d = prediction
    fine = (a - y256) / (0.2 if mode == "editor256" else 0.8)
    coarse = (c - y128) / 0.15
    penalty = (fine.square() + 0.12 * fine.abs()).mean() + 0.35 * (
        coarse.square() + 0.10 * coarse.abs()
    ).mean()
    return (
        penalty
        + 0.075 * F.binary_cross_entropy_with_logits(b, (y256 >= 0.5).float())
        + 0.05 * F.binary_cross_entropy_with_logits(d, (y128 >= 0.5).float())
    )


def source(root, part, n):
    manifest = root / part / "manifest.json"
    doc = read(manifest)
    rows = doc["rows"][:n]
    if (
        len(rows) != n
        or doc["sources"][str(IPAMJ)] != digest(IPAMJ)
        or any(split(r["radical"]) != part for r in rows)
    ):
        raise ValueError("inconsistent training partition")
    teacher = Master(IPAMJ, rows)
    refs = {s: teacher.images(s) for s in (128, 256)}
    inputs = {
        "editor128": images(root / part, "ref", 128)[:n],
        "editor256": images(root / part, "ref", 256)[:n],
        "ft128": refs[128],
    }
    return inputs, refs


def batch(data, rng, count, side, mode):
    x, y = data
    ids = rng.integers(0, len(y[128]), count)
    j, k = rng.integers(0, 129 - side, (2, count))
    args = (ids, j, k, side)
    return (
        patch(x[mode], *args, FORMATS[mode][0] // 128),
        patch(y[256], *args, 2),
        patch(y[128], *args, 1),
    )


@torch.inference_mode()
def predict(model, source, mode):
    if (
        mode not in MODES
        or source.dtype != np.uint8
        or not len(source)
        or source.shape[1:] != (FORMATS[mode][0],) * 2
    ):
        raise ValueError("unaligned input")
    results = []
    for j in range(0, len(source), 8):
        src = torch.from_numpy(source[j : j + 8, None].copy()).float() / 255.0
        mask, high, half, low = model(src, mode)
        results.append(
            (
                torch.round(mask[:, 0].clip(0, 1) * 255).byte().numpy(),
                high[:, 0].numpy(),
                torch.round(half[:, 0].clip(0, 1) * 255).byte().numpy(),
                low[:, 0].numpy(),
            )
        )
    return tuple(np.concatenate(z) for z in zip(*results, strict=True))


def validate(net, valid):
    x, y = valid
    out = {}
    merit = 0.0
    for m in MODES:
        a, b, c, d = predict(net, x[m], m)
        fine = float(np.abs(y[256].astype(np.int16) - a).mean())
        native = float(np.abs(y[128].astype(np.int16) - c).mean())
        before = int(np.count_nonzero((a >= 128) != (y[256] >= 128)))
        after = int(np.count_nonzero((b >= 0) != (y[256] >= 128)))
        small = int(np.count_nonzero((d >= 0) != (y[128] >= 128)))
        out[m] = {
            "mae": fine,
            "low_mae": native,
            "native_flips": before,
            "high_flips": after,
            "low_flips": small,
        }
        merit += fine + native * 0.5 + 0.003 * (after + small) / len(a)
    return out, merit


def location(root):
    return root / "raster-model/restore.npz"


def load(root):
    path = location(root)
    d = read(path.with_suffix(".json"))
    if (
        d["model"] != digest(path)
        or d["formats"] != list(MODES)
        or any(
            d[p] != digest(root / p / "manifest.json") for p in ("train", "validation")
        )
    ):
        raise ValueError("changed restoration model")
    model = Restore(d["width"], d["depth"])
    with np.load(path, allow_pickle=False) as state:
        model.load_state_dict({k: torch.from_numpy(a) for k, a in state.items()})
    return model.to(memory_format=torch.channels_last).eval()


def train(a, initial=None, *, warmup=False):
    torch.manual_seed(46413)
    torch.set_num_threads(a.threads)
    rng = np.random.default_rng(141464 if warmup else 141465)
    start = monotonic()
    path = location(a.root)
    if warmup:
        path = path.with_name("warm-4500.npz")
    steps = 4500 if warmup else a.steps
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    dataset = source(a.root, "train", a.count)
    valid = source(a.root, "validation", 48)
    model = Restore(a.width, a.depth).to(memory_format=torch.channels_last)
    if initial is not None:
        with np.load(initial, allow_pickle=False) as weights:
            model.load_state_dict(
                {key: torch.from_numpy(v) for key, v in weights.items()}
            )
    ema = copy.deepcopy(model).requires_grad_(False).eval()
    rate = 0.0018 if warmup else a.rate
    optimizer = torch.optim.AdamW(model.parameters(), lr=rate)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, 48000 if warmup else steps, eta_min=0.00006 if warmup else 0.00002
    )
    best = float("inf")
    history = []
    if initial is not None:
        metrics, best = validate(ema, valid)
        chosen = 0
        print("starting score", best, flush=True)
        history.append(
            {
                "step": 0,
                "seconds": round(monotonic() - start, 1),
                "quality": best,
                "metrics": metrics,
            }
        )
        record(path, ema)
    recoveries = []
    for step in range(1, steps + 1):
        mode = MODES[(step - 1) % len(MODES)]
        x, t, u = batch(dataset, rng, 20, 24, mode)
        loss = objective(model(x, mode), t, u, mode)
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        optimizer.step()
        scheduler.step()
        with torch.no_grad():
            for param, tgt in zip(model.parameters(), ema.parameters(), strict=True):
                tgt.lerp_(param, max(0.01, 2.0 / (step + 1)))
        if step in (3, 300, steps) or not step % 1500:
            metrics, quality = validate(ema, valid)
            history.append(
                {
                    "step": step,
                    "seconds": round(monotonic() - start, 1),
                    "quality": quality,
                    "metrics": metrics,
                }
            )
            print(
                step,
                round(monotonic() - start, 1),
                round(quality, 5),
                [round(v["mae"], 5) for v in metrics.values()],
                flush=True,
            )
            if quality < best:
                record(path, ema)
                chosen, best = step, quality
            elif not warmup and quality > 1.4 * best:
                # If the network collapses to its input skip connection, discard
                # both the stale optimizer state and the collapsed moving average.
                with np.load(path, allow_pickle=False) as weights:
                    model.load_state_dict(
                        {k: torch.from_numpy(v) for k, v in weights.items()}
                    )
                ema.load_state_dict(model.state_dict())
                rate *= 0.5
                recoveries.append(step)
                if rate <= 0.00002:
                    break
                optimizer = torch.optim.AdamW(model.parameters(), lr=rate)
                scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
                    optimizer, max(1, steps - step), eta_min=0.00002
                )
    save_json(
        path.with_suffix(".json"),
        {
            "model": digest(path),
            "formats": list(MODES),
            "chosen": chosen,
            "initial": digest(initial) if initial is not None else None,
            "rate": 0.0018 if warmup else a.rate,
            "recoveries": recoveries,
            "history": history,
            "width": a.width,
            "depth": a.depth,
            "count": a.count,
            "threads": a.threads,
            "torch": str(torch.__version__),
            **{
                p: digest(a.root / p / "manifest.json") for p in ("train", "validation")
            },
        },
    )
    if warmup:
        return path
    if not np.isclose(validate(load(a.root), valid)[1], best, rtol=1e-6):
        raise ValueError("checkpoint could not be replayed")
    return path


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--width", type=int, default=40)
    p.add_argument("--depth", type=int, default=4)
    p.add_argument("--steps", type=int, default=31500)
    p.add_argument("--rate", type=float, default=0.00028)
    p.add_argument(
        "--initial", type=Path, help="use an existing 4500-step warmup checkpoint"
    )
    p.add_argument("--count", type=int, default=16384)
    args = p.parse_args()
    train(args, args.initial or train(args, warmup=True))
