"""Recover native coverage and signs on the two fine grids from a weight proposal."""

import argparse
import copy
import time
from pathlib import Path

import numpy as np
import torch
from comparison import read
from master_data import MORE_WEIGHTS, WEIGHTS, dataset, location
from metrics import save_json
from phase import record
from prepare import digest
from torch import nn
from torch.nn import functional as F
from weight import AUDIT


class Calibrate(nn.Module):
    """Share edge evidence between the continuous and binary outputs."""

    def __init__(self, width=32, *, style_condition=False):
        super().__init__()
        self.first = nn.Conv2d(14 + int(style_condition), width, 3, padding=1)
        self.blocks = nn.ModuleList(
            [
                nn.Sequential(
                    nn.Conv2d(width, width, 3, padding=1),
                    nn.SiLU(),
                    nn.Conv2d(width, width, 3, padding=1),
                )
                for _ in range(3)
            ]
        )
        self.project = nn.Conv2d(width, 9, 3, padding=1)

    def forward(self, source, coarse, weight):
        a = F.pixel_unshuffle(source, 2)
        b = F.pixel_unshuffle(coarse, 2)
        pos = (weight[:, None, None, None] - 400.0) / 300.0
        offset = pos.expand(-1, 1, *b.shape[-2:])
        h = torch.cat([a - 0.5, b - 0.5, 4 * b * (1.0 - b), offset, offset.abs()], 1)
        if self.first.in_channels == 15:
            # The grouped family trial reserves 400 for its Gothic candidate.
            h = torch.cat([h, (offset == 0).to(h.dtype)], 1)
        x = F.silu(self.first(h))
        for stage in self.blocks:
            x = x + 0.25 * stage(x)
        delta = self.project(F.silu(x))
        native = coarse + 0.4 * F.pixel_shuffle(delta[:, :4], 2)
        logits = 8.0 * (native - 0.5) + F.pixel_shuffle(delta[:, 4:8], 2)
        low = 12.0 * (F.avg_pool2d(native, 2) - 0.5) + delta[:, 8:]
        return native, logits, low


def objective(estimates, truth, half):
    mean, logits, low = estimates
    residual = mean - truth
    fine = residual.square() + 0.12 * residual.abs()
    small = (F.avg_pool2d(mean, 2) - half).square()
    high_ce = F.binary_cross_entropy_with_logits(logits, (truth >= 0.5).float())
    half_ce = F.binary_cross_entropy_with_logits(low, (half >= 0.5).float())
    return fine.mean() + 0.3 * small.mean() + 0.06 * high_ce + 0.055 * half_ce


def sample(data, rng, batch, side, anchors=WEIGHTS):
    _, src, coarse, targets = data
    ids = rng.integers(0, len(src), batch)
    weights = rng.integers(0, len(anchors), batch)
    y, x = rng.integers(0, 129 - side, (2, batch))

    def cut(images, scale, by_weight=True):
        entries = zip(ids, weights, y * scale, x * scale, strict=True)
        ext = side * scale
        patches = np.stack(
            [
                (images[i, j] if by_weight else images[i])[a : a + ext, b : b + ext]
                for i, j, a, b in entries
            ]
        )
        return torch.from_numpy(patches[:, None]).float() / 255.0

    return (
        cut(src, 2, False),
        cut(coarse, 2),
        torch.tensor(np.asarray(anchors)[weights], dtype=torch.float32),
        cut(targets[256], 2),
        cut(targets[128], 1),
    )


@torch.inference_mode()
def predict(model, source, base, w):
    if (
        source.shape != base.shape
        or source.shape[1:] != (256, 256)
        or not 300 <= w <= 700
        or source.dtype != np.uint8
        or base.dtype != np.uint8
    ):
        raise ValueError(
            "a pair of registered masks and a supported condition is required"
        )
    result = []
    for j in range(0, len(base), 12):
        sl = slice(j, j + 12)
        a, b = (
            torch.from_numpy(x[sl].copy()[:, None]).float() / 255.0
            for x in (source, base)
        )
        value, logits, low = model(a, b, torch.full([len(a)], float(w)))
        raw = torch.round(255 * value[:, 0].clip(0, 1)).byte()
        result.append((raw.numpy(), logits[:, 0].numpy(), low[:, 0].numpy()))
    return tuple(np.concatenate(x) for x in zip(*result, strict=True))


def validate(model, valid):
    _, source, coarse, tgt = valid
    values = []
    for i in (0, 2):
        w = AUDIT[i]
        pred, logits, low = predict(model, source[:48], coarse[:48, i], w)
        a, b = tgt[256][:48, i], tgt[128][:48, i]
        mae = float(np.abs(a.astype(np.int16) - pred).mean())
        loss = (
            np.logaddexp(0.0, np.where(a >= 128, -logits, logits)).mean()
            + np.logaddexp(0.0, np.where(b >= 128, -low, low)).mean()
        )
        values.append(
            [
                mae,
                float(loss),
                float(
                    (
                        np.count_nonzero((a >= 128) != (logits >= 0))
                        + np.count_nonzero((b >= 128) != (low >= 0))
                    )
                    / len(a)
                ),
            ]
        )
    return np.mean(values, axis=0).tolist()


def path_for(root, refine=False):
    return root / ("master/refined/calibrate.npz" if refine else "master/calibrate.npz")


def load(root, refine=False):
    path = path_for(root, refine)
    recipe = read(path.with_suffix(".json"))
    if recipe["model"] != digest(path) or recipe["weights"] != list(
        MORE_WEIGHTS if refine else WEIGHTS
    ):
        raise ValueError("wrong calibration checkpoint")
    model = Calibrate(recipe["width"])
    with np.load(path, allow_pickle=False) as params:
        model.load_state_dict({k: torch.from_numpy(v) for k, v in params.items()})
    return model.to(memory_format=torch.channels_last).eval()


def critical_loss(logits, truth):
    """Additional sign supervision at risky junctions and isolated ink."""
    from critical import CRITICAL

    with torch.no_grad():
        bits = (truth >= 0.5).float()
        kernel = truth.new_tensor([[1, 2, 4], [8, 0, 16], [32, 64, 128]])
        code = F.conv2d(bits, kernel[None, None], padding=1).long()
        active = torch.from_numpy(CRITICAL)[code]
        # Exclude crop borders. Outside a crop is not necessarily empty.
        impulse = active.float() * ((truth > 0.04) & (truth < 0.96)).float()
        impulse += 2 * ((code == 0) & (bits > 0)).float()
        impulse = impulse[:, :, 1:-1, 1:-1]
    ce = F.binary_cross_entropy_with_logits(logits, bits, reduction="none")
    return (impulse * ce[:, :, 1:-1, 1:-1]).mean()


def train(root, steps, width, threads, refine=False):
    torch.manual_seed(62713)
    torch.set_num_threads(threads)
    rng = np.random.default_rng(551339)
    t = time.monotonic()
    path = path_for(root, refine)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    part = "extra" if refine else "train"
    data = dataset(root, part)
    anchors = MORE_WEIGHTS if refine else WEIGHTS
    valid = dataset(root, "validation")
    net = (
        load(root).train()
        if refine
        else Calibrate(width).to(memory_format=torch.channels_last)
    )
    if refine and net.first.out_channels != width:
        raise ValueError("inconsistent refinement width")
    ema = copy.deepcopy(net).requires_grad_(False).eval()
    opt = torch.optim.AdamW(net.parameters(), lr=0.00032 if refine else 0.0017)
    anneal = torch.optim.lr_scheduler.CosineAnnealingLR(
        opt, steps, eta_min=0.000025 if refine else 0.00009
    )
    history = []
    best = float("inf")
    for step in range(1, steps + 1):
        a, b, w, y, small = sample(data, rng, 20, 28, anchors)
        pred = net(a, b, w)
        value = objective(pred, y, small)
        if refine:
            value = (
                value
                + 0.24 * critical_loss(pred[1], y)
                + 0.20 * critical_loss(pred[2], small)
            )
        opt.zero_grad(set_to_none=True)
        value.backward()
        torch.nn.utils.clip_grad_norm_(
            net.parameters(), max_norm=1.0, error_if_nonfinite=True
        )
        opt.step()
        anneal.step()
        with torch.no_grad():
            for p, q in zip(net.parameters(), ema.parameters(), strict=True):
                q.lerp_(p, max(0.012, 2.0 / (step + 1)))
        if step in (1, 250, steps) or step % 1000 == 0:
            mae, ce, wrong = validate(ema, valid)
            merit = mae + 12.0 * ce + 0.005 * wrong
            history.append(
                {
                    "step": step,
                    "mae": mae,
                    "bce": ce,
                    "flips": wrong,
                    "seconds": round(time.monotonic() - t, 1),
                }
            )
            print(history[-1], flush=True)
            if merit < best:
                best = merit
                chosen = step
                record(path, ema)
    save_json(
        path.with_suffix(".json"),
        {
            "model": digest(path),
            "training": digest(location(root, part) / "dataset.json"),
            "validation": digest(location(root, "validation") / "dataset.json"),
            "history": history,
            "chosen": chosen,
            "width": width,
            "weights": list(anchors),
            **({"parent": digest(path_for(root))} if refine else {}),
            "validation_weights": [300, 700],
            "threads": threads,
            "torch": str(torch.__version__),
        },
    )
    if validate(load(root, refine), valid) != next(
        [e["mae"], e["bce"], e["flips"]] for e in history if e["step"] == chosen
    ):
        raise ValueError("checkpoint replay mismatch")
    print("chosen", chosen, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--steps", type=int, default=24000)
    parser.add_argument("--threads", type=int, default=3)
    parser.add_argument("--width", type=int, default=32)
    parser.add_argument("--refine", action="store_true")
    args = parser.parse_args()
    train(args.root, args.steps, args.width, args.threads, args.refine)
