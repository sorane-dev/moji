"""Estimate threshold signs at other resolutions from one high-quality crop."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from grid_net import load as grid_load
from grid_net import objective, predict
from large_input import QUERY, coarse, features
from large_input_data import CORE, data, policy
from metrics import save_json
from phase import record
from prepare import digest
from scale_net import load as encoder
from torch import nn
from torch.nn import functional as F

SEEDS = {248343: 80, 248347: 112}
CHUNK = 32


class Fusion(nn.Module):
    def __init__(self, dim, width):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(dim, width),
            nn.SiLU(),
            nn.Linear(width, width),
            nn.SiLU(),
            nn.Linear(width, width // 2),
            nn.SiLU(),
            nn.Linear(width // 2, 3),
        )

    def forward(self, x):
        z = self.net(x)
        # Offset the center estimate from the observed 512-pixel integral.
        # It is the third of the 64 fine-grid columns. Use a separate logit
        # because small changes in quantization can invalidate the mean.
        baseline = torch.sinh(x[:, -62])
        mu = baseline + z[:, 0]
        return mu, mu / (0.12 + F.softplus(z[:, 1])), z[:, 2] + x[:, -63]


def validate(net, v):
    x, y, critical, s = v
    values, r, c = predict(net, x)
    mean = 0.5 * (r + c)
    error = (mean >= 0) != (y >= 128)
    cost = np.logaddexp(0, np.where(y >= 128, -mean, mean))
    central = critical & np.isin(s, QUERY)
    stats = {
        "errors": int(error.sum()),
        "critical": int(error[critical].sum()),
        "primary": int(error[central].sum()),
        "n": len(y),
        "loss": float(cost.mean()),
        "mae": float(np.abs(values - y + 127.5).mean()),
        "critical_loss": float(cost[critical].mean()),
        "primary_loss": float(cost[central].mean()),
        "details": {str(k): int(error[critical & (s == k)].sum()) for k in CORE},
    }
    stats["grade"] = (
        stats["loss"] + 0.6 * stats["critical_loss"] + 0.6 * stats["primary_loss"]
    )
    return stats


def path_for(root, seed):
    return root / "large-input" / f"model-{seed}.npz"


def load(root, seed):
    path = path_for(root, seed)
    meta = read(path.with_suffix(".json"))
    if (
        meta["policy"] != policy(root)
        or meta["sha256"] != digest(path)
        or meta["width"] != SEEDS[seed]
    ):
        raise ValueError("changed large-input estimator")
    model = Fusion(meta["dim"], meta["width"])
    with np.load(path, allow_pickle=False) as state:
        model.load_state_dict({k: torch.from_numpy(x) for k, x in state.items()})
    return model.eval()


def train(root, seed, epochs):
    path = path_for(root, seed)
    if path.exists():
        raise FileExistsError(path)
    start = monotonic()
    cfg = policy(root)
    torch.manual_seed(seed)
    train_set = torch.from_numpy(data(root, "cal_train"))
    test = np.asarray(data(root, "cal_validation"), np.float32)
    v = test[:, :-3].copy(), test[:, -3], test[:, -2].astype(bool), test[:, -1]
    if train_set.shape[1] != test.shape[1]:
        raise ValueError("mismatched site features")
    dim = test.shape[1] - 3
    net = Fusion(dim, SEEDS[seed])
    opt = torch.optim.AdamW(net.parameters(), lr=0.0022)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00009)
    best = float("inf")
    history = []
    for epoch in range(1, epochs + 1):
        net.train()
        for idx in torch.randperm(len(train_set)).split(4096):
            batch = train_set[idx].float()
            loss = objective(net, batch[:, :dim], batch[:, dim], batch[:, dim + 1])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
        schedule.step()
        stats = validate(net.eval(), v)
        history.append({"epoch": epoch, "time": round(monotonic() - start, 2), **stats})
        if stats["grade"] < best:
            best = stats["grade"]
            record(path, net)
            winner = epoch
        print(
            seed,
            epoch,
            history[-1]["time"],
            stats["critical"],
            stats["primary"],
            round(stats["grade"], 6),
            flush=True,
        )
    save_json(
        path.with_suffix(".json"),
        {
            "sha256": digest(path),
            "policy": cfg,
            "training": digest(root / "large-input/cal_train/manifest.json"),
            "validation": digest(root / "large-input/cal_validation/manifest.json"),
            "seed": seed,
            "width": SEEDS[seed],
            "dim": dim,
            "history": history,
            "epoch": winner,
            "threads": torch.get_num_threads(),
            "torch": str(torch.__version__),
        },
    )
    if validate(load(root, seed), v)["critical"] != history[winner - 1]["critical"]:
        raise ValueError("reload mismatch")


class Reader:
    def __init__(self, root):
        self.encoder = encoder(root)
        self.head = grid_load(root)
        self.models = [load(root, k) for k in SEEDS]

    def outputs(self, raw, s):
        low = coarse(raw)
        maps = []
        for j in range(0, len(raw), CHUNK):
            sl = slice(j, j + CHUNK)
            x, idx, area = features(raw[sl], low[sl], s, self.encoder, self.head)
            # Reproduce the half-precision calibration features at inference.
            x = x.astype(np.float16).astype(np.float32)
            mu, reg, cls = np.mean([predict(model, x) for model in self.models], axis=0)
            base = (area - 127.5) / 2.5
            base[idx] = (reg + cls) * 0.5
            gray = area.copy()
            gray[idx] = 127.5 + mu
            maps.append(
                (base.clip(-15, 15), np.rint(gray).clip(0, 255).astype(np.uint8))
            )
        return tuple(np.concatenate(z) for z in zip(*maps, strict=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS), choices=SEEDS)
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--threads", type=int, default=1)
    a = p.parse_args()
    torch.set_num_threads(a.threads)
    for s in a.seeds:
        train(a.root, s, a.epochs)
