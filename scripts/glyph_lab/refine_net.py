"""Calibrate additive ink as a distribution using local and global evidence.

Median ink is the Bayes estimator for the additive L1 task. The learned
survival curve is monotone by construction. Its mean and alternative
quantiles remain available for testing uncertainty vs reconstruction.
"""

from pathlib import Path

import numpy as np
import torch
from scipy import ndimage as ndi
from torch import nn
from torch.nn import functional as F

BINS = 16
EPOCHS = 10
MINIMUM = 12
BATCH = 2048
WIDTH = 80
BLUR = (3, 7)
SEED = 18112
TILES = 64
LEVELS = (0.40, 0.50, 0.60)
MODES = ("mean", *(f"q{round(100 * v)}" for v in LEVELS))


def features(tiles, pred):
    """Make a sparse neighbourhood of plausible additions. No answer needed."""
    x, g, w = tiles
    a, b = pred["canonical"], pred["shifted"]
    heat = pred["heat"]
    if (
        any(
            t.shape != (len(x), 128, 128) or t.dtype != np.uint8
            for t in (x, g, w, a, b)
        )
        or heat.shape != (len(x), 2, 16, 16)
        or not np.isfinite(heat).all()
        or np.any(a < x)
        or np.any(b < x)
    ):
        raise ValueError("invalid calibration planes")
    aa = a - x
    bb = b - x
    active = ndi.maximum_filter(np.maximum(aa, bb), size=(1, 3, 3)) > MINIMUM
    i, y, z = np.nonzero(active & (x < 255) & (np.maximum(aa, bb) >= 3))
    arrays = []
    for plane in (x, g, w, aa, bb):
        # The centre 5x5 in each of the directly observed or predicted masks.
        v = np.pad(plane, ((0, 0), (2, 2), (2, 2)))
        windows = np.lib.stride_tricks.sliding_window_view(v, (5, 5), axis=(1, 2))
        arrays.append(windows[i, y, z].reshape(len(i), 25).astype(np.float32) / 255.0)
        k = plane.astype(np.float32) / 255.0
        for d in BLUR:
            arrays.append(ndi.uniform_filter(k, (1, d, d))[i, y, z, None])
    for t in (aa, bb):
        field = t.astype(np.float32) / 255
        support = np.square(field)
        mass = support.sum((1, 2))
        at = ndi.maximum_filter(field, (1, 7, 7))[i, y, z]
        center = field[i, y, z]
        m = field.max((1, 2))[i]
        arrays.append(
            np.column_stack(
                (m, at, center / (m + 0.01), at / (m + 0.01), np.log1p(mass[i]) / 6)
            )
        )
    for h in (heat[:, 0], heat[:, 1]):
        peak = h.max((1, 2))[i]
        high = ndi.maximum_filter(h, (1, 3, 3))[i, y // 8, z // 8]
        site = h[i, y // 8, z // 8]
        arrays.append(
            np.column_stack((peak, high, site, site - peak, high - peak)).clip(-15, 15)
            / 5
        )
    return np.column_stack(arrays).astype(np.float32, copy=False), np.ravel_multi_index(
        (i, y, z), x.shape
    )


def sparse(tiles, pred):
    if not len(tiles[0]):
        raise ValueError("empty input")
    parts = []
    ids = []
    for j in range(0, len(tiles[0]), TILES):
        sl = slice(j, j + TILES)
        u, q = features(
            tuple(t[sl] for t in tiles), {k: v[sl] for k, v in pred.items()}
        )
        parts.append(u)
        ids.append(q + j * 128 * 128)
    return torch.from_numpy(np.concatenate(parts)), np.concatenate(ids)


class Ordinal(nn.Module):
    def __init__(self, n):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(n, WIDTH),
            nn.SiLU(),
            nn.Linear(WIDTH, 48),
            nn.SiLU(),
            nn.Linear(48, BINS + 1),
        )

    def forward(self, x):
        probs = self.net(x).softmax(1)
        # P(change is above threshold k) is a sum over all larger bins.
        return probs[:, 1:].flip(1).cumsum(1).flip(1)


def cumulative(label):
    """Linear interpolation between the adjacent integer-valued bins."""
    k = torch.arange(BINS)[None]
    return (label.float()[:, None] * (BINS / 255) - k).clip(0, 1)


def fit(f, t, ids, weight, seed):
    if (
        not len(ids)
        or len(f) != len(t)
        or weight.shape != t.shape
        or (t < 0).any()
        or (t > 255).any()
        or not np.isfinite(weight).all()
        or np.any(weight <= 0)
    ):
        raise ValueError("malformed pixel training data")
    torch.manual_seed(SEED + seed)
    net = Ordinal(f.shape[1])
    train = torch.from_numpy(ids)
    y = cumulative(torch.from_numpy(t))
    w = torch.from_numpy(weight.astype(np.float32))
    opt = torch.optim.AdamW(net.parameters(), lr=0.003, weight_decay=0.002)
    progress = []
    for epoch in range(EPOCHS):
        for group in opt.param_groups:
            group["lr"] = 0.003 * (1 - 0.9 * (epoch / (EPOCHS - 1)) ** 2)
        total = 0
        order = train[torch.randperm(len(train))]
        net.train()
        for index in order.split(BATCH):
            a = net(torch.index_select(f, 0, index)).clamp(1e-6, 1.0 - 1e-6)
            b = torch.index_select(y, 0, index)
            loss = F.binary_cross_entropy(a, b, reduction="none").mean(1)
            marginal = (a.mean(1) - b.mean(1)).abs()
            value = ((loss + 0.2 * marginal) * w[index]).mean()
            opt.zero_grad(set_to_none=True)
            value.backward()
            opt.step()
            total += float(value.detach()) * len(index)
        progress.append(total / len(order))
    if not np.isfinite(progress).all():
        raise ValueError("invalid ordinal training")
    return net.eval(), progress


def save(model, path):
    np.savez(
        Path(path), **{k: v.detach().numpy() for k, v in model.state_dict().items()}
    )


def restore(path):
    with np.load(path, allow_pickle=False) as state:
        net = Ordinal(state["net.0.weight"].shape[1])
        net.load_state_dict({k: torch.from_numpy(v) for k, v in state.items()})
    return net.eval()


@torch.inference_mode()
def estimate(net, f, ids=None):
    if ids is None:
        ids = np.arange(len(f))
    out = np.empty((len(ids), BINS), np.float32)
    for i in range(0, len(ids), 8192):
        sl = slice(i, i + 8192)
        batch = torch.index_select(f, 0, torch.from_numpy(ids[sl]))
        out[sl] = net(batch).numpy()
    return out


def masks(source, index, p):
    if (
        p.shape != (len(index), BINS)
        or source.dtype != np.uint8
        or not np.isfinite(p).all()
        or (np.diff(p, axis=1) > 1e-5).any()
        or (p < 0).any()
        or (p > 1.00001).any()
    ):
        raise ValueError("invalid cumulative curves")

    # An interpolated step approximates a quantile. A width of 0.18 gives
    # gray antialiased boundaries and keeps confident predictions intact.
    def apply(v):
        result = source.copy()
        initial = source.ravel()[index].astype(np.int16)
        result.flat[index] = np.minimum(255, initial + np.rint(v.mean(1) * 255)).astype(
            np.uint8
        )
        return result

    out = {"mean": apply(p)}
    for v, k in zip(LEVELS, MODES[1:], strict=True):
        out[k] = apply(np.clip(0.5 + (p + v - 1) / 0.18, 0, 1))
    return out
