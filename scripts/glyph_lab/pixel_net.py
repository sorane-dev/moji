"""Predict the probability of a connection under low-resolution rendering."""

import argparse
import time
from pathlib import Path

import numpy as np
import torch
from comparison import read
from critical import sensitive
from critical import windows as neighborhood
from fidelity import Master
from highres import IPAMJ
from metrics import save_json
from phase import record
from pixel_vote import CONTEXT, windows
from prepare import digest
from quality import aggregate, metrics
from raster_proxy import master
from torch import nn
from torch.nn import functional as F


class Vote(nn.Module):
    """Share local edge evidence, then estimate a location and a noise scale per phase."""

    def __init__(self, s, width=24):
        super().__init__()
        # Folding subpixels into channels retains the distances to the grid.
        self.s = s
        self.net = nn.Sequential(
            nn.Conv2d(8, width, 3, bias=False),
            nn.BatchNorm2d(width),
            nn.SiLU(),
            nn.Conv2d(width, width, 3, bias=False),
            nn.BatchNorm2d(width),
            nn.SiLU(),
            nn.Conv2d(width, 16, 3, padding=1, bias=False),
            nn.BatchNorm2d(16),
            nn.SiLU(),
        )
        n = (CONTEXT[s] // 2 - 4) ** 2 * 16
        self.head = nn.Sequential(nn.Linear(n + 1, 96), nn.SiLU(), nn.Linear(96, 18))

    @staticmethod
    def representation(raw):
        n, side, _ = raw.shape
        a = (
            raw.view(n, side // 2, 2, side // 2, 2)
            .transpose(2, 3)
            .reshape(n, side // 2, side // 2, 4)
        )
        ink = a.float() / 127.5 - 1.0
        return torch.cat((ink, 1.0 - ink.abs()), dim=-1).permute(0, 3, 1, 2)

    def forward(self, raw, phase, area):
        return self.decode(self.representation(raw), phase, area)

    def decode(self, x, phase, area):
        n = len(x)
        local = self.net(x).permute(0, 2, 3, 1).flatten(1)
        z = self.head(torch.cat((local, (area[:, None] - 127.5) / 4), dim=1)).view(
            n, 9, 2
        )
        selected = z.gather(1, phase.long()[:, None, None].expand(-1, 1, 2))[:, 0, :]
        value = area + 3.0 * selected[:, 0]
        sigma = 0.24 + F.softplus(selected[:, 1] + 0.65)
        return value, sigma


def loss(values, y):
    value, sigma = values
    logit = (value - 127.5) / sigma
    # Use a robust deviation term. Few reference coverages are far from the
    # linear area estimate, but their sign may matter at a narrow aperture.
    dev = F.smooth_l1_loss(value, y, reduction="none", beta=1.0)
    calibration = (dev / (sigma * 1.6) + sigma.log()).mean()
    sign = F.binary_cross_entropy_with_logits(logit, (y >= 128).float())
    return sign + 0.16 * calibration + 0.08 * dev.mean()


@torch.inference_mode()
def predict(model, features):
    if not len(features[0]):
        return np.empty((2, 0), np.float32)
    tensors = [torch.from_numpy(np.ascontiguousarray(x)) for x in features]
    return torch.cat(
        [
            torch.stack(model(*(v[i : i + 1024] for v in tensors)), dim=0)
            for i in range(0, len(tensors[0]), 1024)
        ],
        dim=1,
    ).numpy()


def forecast(model, raw, s):
    """Return a threshold logit. The outer band is saturated to bound confidence."""
    blocks = []
    for j in range(0, len(raw), 128):
        features, idx, area = windows(raw[j : j + 128], s, 24)
        mean, width = predict(model, features)
        logit = (area - 127.5) / 3
        logit[idx] = (mean - 127.5) / width
        blocks.append(logit.clip(-15, 15))
    return np.concatenate(blocks)


def report(ref, valid, logits, values):
    _, idx, area = valid
    y = ref[idx]
    errors = (logits >= 0) != (y >= 128)
    dispute = sensitive(neighborhood(ref, idx))
    entropy = np.logaddexp(0, np.where(y >= 128, -logits, logits))
    binary = np.where(area >= 127.5, 255, 0).astype(np.uint8)
    binary[idx] = np.where(logits >= 0, 255, 0)
    stat = aggregate([metrics(y, x) for y, x in zip(ref, binary, strict=True)])
    return {
        "bce": float(np.mean(entropy)),
        "critical_bce": float(entropy[dispute].mean()),
        "rmse": float(np.sqrt(np.mean((values - y) ** 2))),
        "errors": int(errors.sum()),
        "critical_errors": int(errors[dispute].sum()),
        "changed": stat["changed"],
        "lost": stat["lost"],
    }


def validate(model, ref, valid):
    values, scale = predict(model, valid[0])
    return report(ref, valid, np.clip((values - 127.5) / scale, -15, 15), values)


def load(root, s):
    file = root / "voting" / f"pixel{s}.npz"
    cfg = read(file.with_suffix(".json"))
    if cfg["size"] != s or cfg["model"] != digest(file):
        raise ValueError("incompatible low-resolution model")
    net = Vote(s, cfg["channels"])
    with np.load(file, allow_pickle=False) as array:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in array.items()})
    return net.to(memory_format=torch.channels_last).eval()


def data(root, s):
    folder = root / "voting" / f"train{s}"
    plan = read(folder / "manifest.json")
    if (
        plan["size"] != s
        or plan["width"] != CONTEXT[s]
        or plan["training"] != digest(root / "train/manifest.json")
        or plan["font"] != digest(IPAMJ)
        or any(digest(folder / k) != h for k, h in plan["hashes"].items())
    ):
        raise ValueError("pixel examples have changed")
    n = plan["n"]
    x = np.memmap(folder / "images", np.uint8, "c", shape=(n, CONTEXT[s], CONTEXT[s]))
    y = np.memmap(folder / "labels", np.float32, "c", shape=(n, 3))
    return torch.from_numpy(x), torch.from_numpy(y)


def train(root, s, epochs, width, threads, limit=None):
    torch.set_num_threads(threads)
    torch.manual_seed(10133 + s)
    start = time.monotonic()
    x, y = data(root, s)
    rows = master(root, "validation")
    master_val = Master(IPAMJ, rows)
    ref = master_val.images(s)
    val = windows(master_val.images(256), s, 24)
    net = Vote(s, width).to(memory_format=torch.channels_last)
    optimizer = torch.optim.AdamW(net.parameters(), lr=0.002)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, epochs, eta_min=0.00008
    )
    print("examples", len(x), "loading", round(time.monotonic() - start, 1), flush=True)
    target = root / "voting" / f"pixel{s}.npz"
    if limit is None and target.exists():
        raise FileExistsError(target)
    best = None
    history = []
    for epoch in range(1, epochs + 1):
        net.train()
        t = time.monotonic()
        groups = torch.randperm(len(x)).split(1024)
        for ids in groups[:limit]:
            tile = x.index_select(0, ids)
            meta = y.index_select(0, ids)
            z = loss(net(tile, meta[:, 0], meta[:, 1]), meta[:, 2])
            optimizer.zero_grad(set_to_none=True)
            z.backward()
            optimizer.step()
        schedule.step()
        net.eval()
        stats = validate(net, ref, val)
        elapsed = time.monotonic() - t
        history.append(dict(epoch=epoch, seconds=elapsed, **stats))
        print(
            epoch,
            round(elapsed, 2),
            "projected",
            round(elapsed * len(groups) / len(groups[:limit]), 2),
            *[round(v, 5) for v in stats.values()],
            flush=True,
        )
        if limit is not None:
            return
        key = (stats["bce"] + stats["critical_bce"]) / 2
        if best is None or key < best:
            chosen = epoch
            best = key
            record(target, net)
    save_json(
        target.with_suffix(".json"),
        {
            "model": digest(target),
            "channels": width,
            "size": s,
            "dataset": digest(root / "voting" / f"train{s}" / "manifest.json"),
            "validation": digest(root / "validation/manifest.json"),
            "torch": str(torch.__version__),
            "threads": threads,
            "selected": chosen,
            "history": history,
            "elapsed": time.monotonic() - start,
        },
    )
    replay = validate(load(root, s), ref, val)
    if (
        replay["errors"] != history[chosen - 1]["errors"]
        or abs(replay["bce"] - history[chosen - 1]["bce"]) > 1e-6
    ):
        raise ValueError("reloaded checkpoint does not match")
    print("chosen", chosen, replay)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("size", type=int, choices=CONTEXT)
    p.add_argument("--epochs", type=int, default=32)
    p.add_argument("--channels", type=int, default=24)
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--benchmark", type=int)
    a = p.parse_args()
    train(a.root, a.size, a.epochs, a.channels, a.threads, a.benchmark)
