"""Train a probabilistic readout of the image encoder and ink integrals."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from critical import sensitive, windows
from fidelity import Master
from grid_data import source
from grid_features import encode
from highres import IPAMJ
from metrics import save_json
from phase import record
from prepare import digest
from raster_proxy import master
from scale_data import TRAIN_SIZES, teach
from scale_net import load as load_encoder
from torch import nn
from torch.nn import functional as F


class Readout(nn.Module):
    def __init__(self, n, width=64):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(n, width),
            nn.SiLU(),
            nn.Linear(width, width),
            nn.SiLU(),
            nn.Linear(width, 32),
            nn.SiLU(),
            nn.Linear(32, 3),
        )

    def forward(self, x):
        z = self.net(x)
        # Start from the continuous encoder and learn a calibrated correction.
        center = torch.sinh(x[:, 9])
        mu = center + z[:, 0]
        temp = 0.16 + F.softplus(z[:, 1])
        return mu, mu / temp, z[:, 2] + x[:, 10]


def objective(model, x, target, important):
    value, reg, cls = model(x)
    yes = (target >= 128).float()
    loss = F.binary_cross_entropy_with_logits(cls, yes, reduction="none")
    loss += 0.6 * F.binary_cross_entropy_with_logits(reg, yes, reduction="none")
    loss += 0.12 * F.smooth_l1_loss(value, target - 127.5, reduction="none")
    return (loss * (1.0 + 1.5 * important)).mean()


@torch.inference_mode()
def predict(model, x):
    items = torch.from_numpy(x)
    if not len(x):
        return np.empty((3, 0), np.float32)
    outputs = [torch.stack(model(block), dim=0) for block in items.split(8192)]
    return torch.cat(outputs, dim=1).numpy()


def validation(root):
    teacher = Master(IPAMJ, master(root, "validation")[:160])
    raw = teacher.images(256)
    encoder = load_encoder(root)
    sets = []
    for s in TRAIN_SIZES:
        x, idx, _ = encode(
            raw, s, encoder, limit=72, rng=np.random.default_rng(4494 + s)
        )
        y = teach(teacher, s)
        sets.append((x, y[idx], sensitive(windows(y, idx))))
    return tuple(np.concatenate(a) for a in zip(*sets, strict=True))


def score(net, valid):
    x, y, active = valid
    _, reg, cls = predict(net, x)
    p = (reg + cls) / 2
    errors = (p >= 0) != (y >= 128)
    cost = np.logaddexp(0, np.where(y >= 128, -p, p))
    return {
        "loss": float(cost.mean()),
        "critical_loss": float(cost[active].mean()),
        "errors": int(errors.sum()),
        "critical_errors": int(errors[active].sum()),
        "prior_errors": int(((x[:, 10] >= 0) != (y >= 128))[active].sum()),
    }


def load(root):
    p = root / "grid/readout.npz"
    settings = read(p.with_suffix(".json"))
    if (
        settings["model"] != digest(p)
        or settings["encoder"] != digest(root / "scale/continuous.npz")
        or settings["validation"] != digest(root / "validation/manifest.json")
    ):
        raise ValueError("changed grid model")
    net = Readout(settings["columns"], settings["width"])
    with np.load(p, allow_pickle=False) as state:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in state.items()})
    return net.eval()


def train(root, args):
    start = monotonic()
    torch.set_num_threads(args.threads)
    torch.manual_seed(206829)
    folder = root / "grid/train"
    data = read(folder / "manifest.json")
    if (
        data["prior"] != source(root)
        or digest(folder / "sites") != data["digest"]
        or digest(root / "scale/train/manifest.json")
        != read(root / "scale/continuous.json")["training"]
    ):
        raise ValueError("unexpected training features")
    n = sum(data["sites"].values())
    dim = data["columns"] - 2
    inputs = torch.from_numpy(
        np.memmap(folder / "sites", np.float32, "c", shape=(n, dim + 2))
    )
    valid = validation(root)
    model = Readout(dim, args.width)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.002)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, args.epochs, eta_min=0.00006
    )
    path = root / "grid/readout.npz"
    if path.exists():
        raise FileExistsError(path)
    stats = []
    best = float("inf")
    for epoch in range(args.epochs):
        model.train()
        for keys in torch.randperm(n).split(3072):
            batch = inputs[keys]
            loss = objective(model, batch[:, :dim], batch[:, dim], batch[:, dim + 1])
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(
                model.parameters(), 1.0, error_if_nonfinite=True
            )
            optimizer.step()
        scheduler.step()
        report = score(model.eval(), valid)
        grade = report["critical_loss"] + report["loss"]
        stats.append(
            {"epoch": epoch + 1, "seconds": round(monotonic() - start, 1), **report}
        )
        if grade < best:
            best = grade
            record(path, model)
            chosen = epoch + 1
        print(stats[-1], flush=True)
    save_json(
        path.with_suffix(".json"),
        {
            "model": digest(path),
            "columns": dim,
            "width": args.width,
            "training": digest(folder / "manifest.json"),
            "validation": digest(root / "validation/manifest.json"),
            "encoder": data["prior"]["encoder"],
            "chosen": chosen,
            "history": stats,
            "threads": args.threads,
        },
    )
    if (
        score(load(root), valid)["critical_errors"]
        != stats[chosen - 1]["critical_errors"]
    ):
        raise ValueError("reloaded model differs from selection")
    print("chosen", chosen, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--width", type=int, default=64)
    p.add_argument("--threads", type=int, default=2)
    args = p.parse_args()
    train(args.root, args)
