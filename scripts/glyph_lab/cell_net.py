"""Partial-pixel regression with a learned local quadrature rule.

Every sampled edge contributes a signed correction. A second network sees
the sum of these features, never the glyph, its absolute coordinates or
the reference image. Integer alpha labels also supply a threshold loss.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from cell_data import COLUMNS, FINE, SOURCE, blocks, location, select, tensors
from comparison import read
from metrics import save_json
from phase import record
from prepare import digest
from torch import nn
from torch.nn import functional as F

SEEDS = (141724, 141727)
BATCH = 1536


class Integral(nn.Module):
    def __init__(self, s, width=40, side=SOURCE):
        super().__init__()
        self.side = side
        self.scale = 0.125 * 256 * (s / side) ** 2
        self.local = nn.Sequential(
            nn.Linear(COLUMNS, width),
            nn.SiLU(),
            nn.Linear(width, 32),
            nn.SiLU(),
            nn.Linear(32, 16),
        )
        self.head = nn.Sequential(
            nn.Linear(17, 32), nn.SiLU(), nn.Linear(32, 16), nn.SiLU(), nn.Linear(16, 3)
        )

    def forward(self, x, owner, base):
        z = self.local(x)
        fields = z.new_zeros((len(base), 16)).index_add_(0, owner, z)
        prior = base + self.scale * fields[:, 0]
        params = self.head(torch.cat((fields * 0.25, prior[:, None]), 1))
        mu = prior + params[:, 0]
        logit = mu / (0.10 + F.softplus(params[:, 1]))
        aux = params[:, 2] + mu
        return torch.stack((mu, logit, aux), 1)


def objective(y, z):
    target = y[:, 2] - 127.5
    cls = (target > 0).float()
    delta = F.smooth_l1_loss(z[:, 0], target, reduction="none", beta=0.6)
    p = F.binary_cross_entropy_with_logits(z[:, 1], cls, reduction="none")
    q = F.binary_cross_entropy_with_logits(z[:, 2], cls, reduction="none")
    return ((0.3 * delta + p + 0.5 * q) * (1.0 + y[:, 3])).mean()


def groups(x, y, count=BATCH):
    step = np.r_[0, np.cumsum(y[:, 0].astype(np.int64))]
    if step[-1] != len(x):
        raise ValueError("wrong cell counts")
    for j in range(0, len(y), count):
        target = y[j : j + count]
        src = x[step[j] : step[j + len(target)]]
        yield (
            src,
            target,
            np.repeat(np.arange(len(target)), target[:, 0].astype(np.int64)),
        )


def tensor(arrays):
    a, y, c = arrays
    x = torch.from_numpy(a).float()
    owner = torch.from_numpy(c).long()
    return x, owner, torch.from_numpy(y).float()


@torch.inference_mode()
def predict(net, groups):
    result = []
    for block in groups:
        x, owner, y = tensor(block)
        result.append(net(x, owner, y[:, 1] - 128).numpy())
    return np.concatenate(result)


def score(y, z):
    actual = y[:, 2]
    critical = y[:, 3] > 0
    logits = z[:, 1:].mean(1)
    err = (logits >= 0) != (actual >= 128)
    loss = np.logaddexp(0, np.where(actual >= 128, -logits, logits))
    mae = np.abs(z[:, 0] - (actual - 127.5))
    if not np.isfinite(z).all() or not np.any(critical):
        raise ValueError("invalid holdout statistics")
    return {
        "errors": int(err.sum()),
        "critical": int(err[critical].sum()),
        "n": len(y),
        "important": int(critical.sum()),
        "loss": float(loss.mean()),
        "critical_loss": float(loss[critical].mean()),
        "mae": float(mae.mean()),
        "grade": float(loss.mean() + 0.5 * loss[critical].mean() + 0.02 * mae.mean()),
    }


def path_for(root, s, seed, side=SOURCE):
    return location(root, side, s) / f"net-{seed}.npz"


def signature(root, s, side=SOURCE):
    return {
        k: digest(location(root, side, s) / k / "manifest.json")
        for k in ("train", "cal_validation")
    }


def load(root, s, seed, side=SOURCE):
    path = path_for(root, s, seed, side)
    info = read(path.with_suffix(".json"))
    if (
        info["model"] != digest(path)
        or info["seed"] != seed
        or info["size"] != s
        or info["data"] != signature(root, s, side)
    ):
        raise ValueError("incorrect integral model")
    net = Integral(s, info["width"], side)
    with np.load(path, allow_pickle=False) as weights:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in weights.items()})
    return net.eval()


def train(root, s, seed, epochs, width, side=SOURCE):
    path = path_for(root, s, seed, side)
    if path.exists():
        raise FileExistsError(path)
    start = monotonic()
    torch.manual_seed(seed)
    train_x, train_y = tensors(root, "train", s, side)
    train_groups = list(groups(train_x, train_y))
    val_x, val_y = tensors(root, "cal_validation", s, side)
    val_groups = list(groups(val_x, val_y))
    net = Integral(s, width, side)
    opt = torch.optim.AdamW(net.parameters(), lr=0.0026, weight_decay=0.002)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00014)
    best = float("inf")
    history = []
    print("started", s, len(train_groups), len(train_y), len(train_x), flush=True)
    for epoch in range(1, epochs + 1):
        net.train()
        for i in torch.randperm(len(train_groups)):
            x, owner, y = tensor(train_groups[i])
            out = net(x, owner, y[:, 1] - 128)
            loss = objective(y, out)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 2.0, error_if_nonfinite=True
            )
            opt.step()
        schedule.step()
        stats = score(val_y, predict(net.eval(), val_groups))
        history.append(
            {"epoch": epoch, "seconds": round(monotonic() - start, 2), **stats}
        )
        if stats["grade"] < best:
            best = stats["grade"]
            record(path, net)
            chosen = epoch
        print(
            s,
            seed,
            epoch,
            history[-1]["seconds"],
            stats["errors"],
            stats["critical"],
            round(stats["mae"], 4),
            round(stats["grade"], 6),
            flush=True,
        )
    save_json(
        path.with_suffix(".json"),
        {
            "data": signature(root, s, side),
            "model": digest(path),
            "seed": seed,
            "size": s,
            "width": width,
            "epoch": chosen,
            "history": history,
            "torch": str(torch.__version__),
            "threads": torch.get_num_threads(),
        },
    )
    restored = score(val_y, predict(load(root, s, seed, side), val_groups))
    if restored["critical"] != history[chosen - 1]["critical"]:
        raise ValueError("checkpoint inconsistency")


def forecast(nets, raw, s, band=20, *, units=2048):
    if not nets or any(net.side != raw.shape[-1] for net in nets):
        raise ValueError("no quadrature predictors")
    outputs = []
    for j in range(0, len(raw), 64):
        images = raw[j : j + 64]
        area, idx = select(images, s, band)
        level = np.repeat(((area - 127.5) / 2.5)[None], 3, axis=0)
        level[0] = area - 127.5
        begin = 0
        for x, count, base in blocks(images, s, idx, units=units):
            table = np.column_stack((count, base)).astype(np.float32)
            batches = list(groups(x, table))
            z = np.mean([predict(net, batches) for net in nets], axis=0)
            region = tuple(v[begin : begin + len(z)] for v in idx)
            level[(slice(None), *region)] = z.T
            begin += len(z)
        if begin != len(idx[0]):
            raise ValueError("incorrect inference count")
        outputs.append(level)
    return np.concatenate(outputs, axis=1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("size", type=int, choices=FINE)
    p.add_argument("--side", choices=(256, 512), type=int, default=SOURCE)
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    p.add_argument("--width", type=int, default=40)
    p.add_argument("--epochs", type=int, default=22)
    a = p.parse_args()
    torch.set_num_threads(a.threads)
    for k in a.seeds:
        train(a.root, a.size, k, a.epochs, a.width, a.side)
