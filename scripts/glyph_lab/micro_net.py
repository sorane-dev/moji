"""Fit a residual renderer to packed subpixel observations.

The same observations exported by the wgpu pilot can be reduced by a
sparse segment sum. Keep small and large grids separate, and report both
critical-site metrics and calibration on validation radicals.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from metrics import save_json
from micro_data import SMALL, folder
from micro_fragments import COUNT, DIM, arrays
from phase import record
from prepare import digest
from torch import nn
from torch.nn import functional as F

SEEDS = {"integrate": 733763, "detail": 733777}
EPOCHS = 16
BATCH = 1536


class Fragment(nn.Module):
    def __init__(self, s, key):
        super().__init__()
        if s not in SMALL or key not in SEEDS:
            raise ValueError("unknown micro model")
        self.s = s
        self.detail = key == "detail"
        width = 112 if self.detail else 80
        self.encoder = nn.Sequential(
            nn.Linear(DIM, width),
            nn.SiLU(),
            nn.Linear(width, 48),
            nn.SiLU(),
            nn.Linear(48, 24),
        )
        self.head = nn.Sequential(
            nn.Linear(49 if self.detail else 25, 32), nn.SiLU(), nn.Linear(32, 3)
        )

    def forward(self, x, groups, base):
        v = self.encoder(x)
        # Square sums expose differences between a continuous straight stem
        # and multiple independent ends, even when total coverage is equal.
        if self.detail:
            v = torch.cat([v, v.square()], 1)
        fields = v.new_zeros(len(base), v.size(1)).index_add_(0, groups, v) / (
            COUNT[self.s] ** 0.5
        )
        prior = base + fields[:, 0]
        shift, temperature, decision = self.head(
            torch.cat([fields, prior[:, None]], 1)
        ).unbind(1)
        mean = prior + shift
        logit = mean / (0.07 + temperature.clamp(-4, 4).exp())
        return torch.stack([mean, logit, mean + decision], 1)


def loss(z, y, detail):
    target = y[:, 1] - 127.5
    signed = (target > 0).float()
    gray = (torch.square(z[:, 0] - target) + 0.16).sqrt()
    a = F.binary_cross_entropy_with_logits(z[:, 1], signed, reduction="none")
    b = F.binary_cross_entropy_with_logits(z[:, 2], signed, reduction="none")
    w = 1 + (1.0 + 1.5 * detail) * y[:, 2] + 2.0 * y[:, 3]
    return ((0.3 * gray + a + 0.45 * b) * w).mean()


class Groups:
    def __init__(self, data, batch=BATCH):
        self.patches, self.counts, self.targets = data
        self.offset = np.r_[0, self.counts.astype(np.int64).cumsum()]
        if (
            len(self.patches) != self.offset[-1]
            or len(self.targets) != len(self.counts)
            or not len(self.targets)
            or batch < 1
        ):
            raise ValueError("unpaired fragment groups")
        self.batch = batch

    def __len__(self):
        return (len(self.targets) + self.batch - 1) // self.batch

    def __getitem__(self, j):
        if not 0 <= j < len(self):
            raise IndexError(j)
        a = j * self.batch
        b = min(len(self.targets), a + self.batch)
        data = self.patches[self.offset[a] : self.offset[b]]
        owners = np.repeat(np.arange(b - a, dtype=np.int64), self.counts[a:b])
        return (
            torch.from_numpy(data.astype(np.float32)),
            torch.from_numpy(owners),
            torch.from_numpy(self.targets[a:b]),
        )


@torch.inference_mode()
def predictions(model, data):
    return torch.cat([model(x, owner, y[:, 0]) for x, owner, y in data]).numpy()


def evaluate(rows, z):
    base, y, critical, rare = rows.T
    critical = critical > 0
    actual = y >= 128
    mean, reg, head = z.T
    score = 0.5 * (reg + head)
    shift = (score >= 0) != actual
    errors = np.abs(mean - y + 127.5)
    cost = np.logaddexp(0, np.where(actual, -score, score))
    if not np.isfinite(z).all() or not critical.any():
        raise ValueError("invalid site responses")
    return {
        "sites": len(mean),
        "mae": float(errors.mean()),
        "wrong": int(shift.sum()),
        "area_error": int(np.sum((base >= 0) != actual)),
        "critical": int(critical.sum()),
        "critical_errors": int(shift[critical].sum()),
        "missed_dots": int(shift[rare > 0].sum()),
        "loss": float(cost.mean()),
        "local": float(cost[critical].mean()),
        "grade": float(
            cost.mean() + cost[critical].mean() * 0.65 + 0.025 * errors.mean()
        ),
    }


def path(root, s, key):
    return folder(root, key, s) / "model.npz"


def config(root, s, key):
    return {
        "grid": s,
        "seed": SEEDS[key] + s,
        "mode": key,
        "batch": BATCH,
        "epochs": EPOCHS,
        "sets": [
            digest(folder(root, p, s) / "packed.json")
            for p in ("train", "cal_validation")
        ],
    }


def read_model(root, s, key):
    file = path(root, s, key)
    token = read(file.with_suffix(".json"))
    if (
        not token["complete"]
        or token["config"] != config(root, s, key)
        or token["model"] != digest(file)
    ):
        raise ValueError("invalid micro estimator")
    net = Fragment(s, key)
    with np.load(file, allow_pickle=False) as d:
        net.load_state_dict({k: torch.from_numpy(t) for k, t in d.items()})
    return net.eval()


def train(root, s, key, *, benchmark=False):
    start = monotonic()
    meta = config(root, s, key)
    file = path(root, s, key)
    if not benchmark:
        file.parent.mkdir(exist_ok=False)
    torch.manual_seed(meta["seed"])
    validation = Groups(arrays(root, "cal_validation", s))
    training = Groups(arrays(root, "train", s))
    model = Fragment(s, key)
    opt = torch.optim.AdamW(model.parameters(), lr=0.0021, weight_decay=0.002)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt, EPOCHS, eta_min=0.00010)
    best = np.inf
    history = []
    print(
        key,
        s,
        "start",
        len(training),
        len(validation),
        round(monotonic() - start, 2),
        flush=True,
    )
    for epoch in range(1, EPOCHS + 1):
        model.train()
        order = torch.randperm(len(training)).tolist()
        now = monotonic()
        for j, i in enumerate(order):
            x, owners, y = training[i]
            z = model(x, owners, y[:, 0])
            value = loss(z, y, model.detail)
            opt.zero_grad(set_to_none=True)
            value.backward()
            torch.nn.utils.clip_grad_norm_(
                model.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
            if epoch == 1 and j in (31, 159, 511):
                print(
                    s,
                    "step",
                    j + 1,
                    float(value.detach()),
                    round(monotonic() - now, 2),
                    flush=True,
                )
            if benchmark and j == 159:
                break
        scheduler.step()
        report = evaluate(validation.targets, predictions(model.eval(), validation))
        report.update(epoch=epoch, seconds=round(monotonic() - now, 2))
        print(s, key, report, flush=True)
        if benchmark:
            return
        history.append(report)
        if report["grade"] < best:
            best = report["grade"]
            chosen = epoch
            record(file, model)
        save_json(
            file.with_suffix(".json"),
            {
                "config": meta,
                "chosen": chosen,
                "model": digest(file),
                "history": history,
                "complete": epoch == EPOCHS,
            },
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("size", choices=SMALL, type=int)
    p.add_argument("name", choices=SEEDS)
    p.add_argument("--threads", type=int, default=2)
    p.add_argument("--benchmark", action="store_true")
    a = p.parse_args()
    torch.set_num_threads(a.threads)
    train(a.root, a.size, a.name, benchmark=a.benchmark)
