"""One continuous scale-conditioned predictor, including non-integral reductions."""

import argparse
import time
from pathlib import Path

import numpy as np
import torch
from comparison import read
from fidelity import Master
from highres import IPAMJ
from metrics import save_json
from phase import record
from pixel_net import loss
from prepare import digest
from raster_proxy import master
from scale_data import CONTEXT, TRAIN_SIZES, crops, teach
from torch import nn


def fold(x):
    n, w, _ = x.shape
    return (
        x.reshape(n, w // 2, 2, w // 2, 2).transpose(2, 3).reshape(n, w // 2, w // 2, 4)
    )


class Scaled(nn.Module):
    """Condition a shared encoder on the pixel footprint and the offset on each axis."""

    def __init__(self, width=24):
        super().__init__()
        self.register_buffer(
            "axis", torch.arange(CONTEXT, dtype=torch.float32)[None, :] - CONTEXT / 2
        )
        self.net = nn.Sequential(
            nn.Conv2d(12, width, 3, bias=False),
            nn.BatchNorm2d(width),
            nn.SiLU(),
            nn.Conv2d(width, width, 3, bias=False),
            nn.BatchNorm2d(width),
            nn.SiLU(),
            nn.Conv2d(width, 16, 3, padding=1, bias=False),
            nn.BatchNorm2d(16),
            nn.SiLU(),
        )
        self.condition = nn.Sequential(nn.Linear(10, 32), nn.SiLU(), nn.Linear(32, 128))
        self.projection = nn.Linear((CONTEXT // 2 - 4) ** 2 * 16, 128)
        self.head = nn.Sequential(
            nn.SiLU(), nn.Linear(128, 48), nn.SiLU(), nn.Linear(48, 2)
        )

    def footprint(self, info):
        offset = info[:, :2]
        span = info[:, 2:3]
        lower = offset - span * 0.5
        upper = offset + span * 0.5
        widths = (
            torch.minimum(self.axis[:, None] + 1.0, upper[:, :, None])
            - torch.maximum(self.axis[:, None], lower[:, :, None])
        ).clamp_min(0.0)
        overlap = widths[:, 0, :, None] * widths[:, 1, None, :]
        physical = torch.cat(
            (
                offset * 2.0,
                torch.log2(span) / 2.0 - 1.0,
                1.0 / span,
                lower - torch.round(lower),
                upper - torch.round(upper),
                (info[:, 3:4] - 127.5) / 4.0,
                span / 8.0,
            ),
            1,
        )
        return overlap, physical

    def forward(self, raw, info):
        overlap, location = self.footprint(info)
        x = fold(raw).float() / 127.5 - 1.0
        patch = torch.cat((x, 1.0 - x.abs(), fold(overlap)), dim=3)
        features = self.net(patch.permute(0, 3, 1, 2)).permute(0, 2, 3, 1).flatten(1)
        z = self.head(self.projection(features) + self.condition(location))
        return info[:, 3] + 3.0 * z[:, 0], 0.24 + nn.functional.softplus(z[:, 1] + 0.65)


@torch.inference_mode()
def predict(net, x, info):
    if not len(x):
        return np.empty((2, 0), np.float32)
    ink = torch.from_numpy(x)
    positions = torch.from_numpy(info)
    return torch.cat(
        [
            torch.stack(net(ink[i : i + 1024], positions[i : i + 1024]), dim=0)
            for i in range(0, len(x), 1024)
        ],
        dim=1,
    ).numpy()


def forecast(model, raw, s):
    if not 16 <= s <= 224:
        raise ValueError("supported 16..224 px")
    pieces = []
    for j in range(0, len(raw), 64):
        x, info, idx, area = crops(raw[j : j + 64], s)
        values, scale = predict(model, x, info)
        logits = (area - 127.5) / 2.5
        logits[idx] = (values - 127.5) / scale
        pieces.append(logits.clip(-15, 15))
    return np.concatenate(pieces)


def load(root):
    path = root / "scale/continuous.npz"
    plan = read(path.with_suffix(".json"))
    if plan["model"] != digest(path) or plan["size"] != CONTEXT:
        raise ValueError("incompatible scale network")
    model = Scaled(plan["width"])
    with np.load(path, allow_pickle=False) as weights:
        model.load_state_dict({k: torch.from_numpy(v) for k, v in weights.items()})
    return model.to(memory_format=torch.channels_last).eval()


def data(root):
    folder = root / "scale/train"
    meta = read(folder / "manifest.json")
    if (
        meta["training"] != digest(root / "train/manifest.json")
        or meta["font"] != digest(IPAMJ)
        or sorted(map(int, meta["sizes"])) != list(TRAIN_SIZES)
        or any(digest(folder / k) != h for k, h in meta["hashes"].items())
    ):
        raise ValueError("changed scale data")
    n = meta["n"]
    return (
        torch.from_numpy(
            np.memmap(folder / "patches", np.uint8, "c", shape=(n, CONTEXT, CONTEXT))
        ),
        torch.from_numpy(
            np.memmap(folder / "observations", np.float32, "c", shape=(n, 5))
        ),
    )


def validation(root):
    check = Master(IPAMJ, master(root, "validation")[:128])
    raw = check.images(256)
    blocks = []
    for s in TRAIN_SIZES:
        x, meta, idx, _ = crops(raw, s, limit=40, rng=np.random.default_rng(1677 + s))
        y = teach(check, s)[idx]
        blocks.append((x, meta, y))
    return [np.concatenate(group) for group in zip(*blocks, strict=True)]


def stats(model, valid):
    x, info, y = valid
    value, scale = predict(model, x, info)
    logits = (value - 127.5) / scale
    loss = float(np.logaddexp(0, np.where(y >= 128, -logits, logits)).mean())
    n = int(np.count_nonzero((value >= 127.5) != (y >= 128)))
    return {
        "bce": loss,
        "errors": n,
        "n": len(y),
        "rmse": float(np.sqrt(np.mean((value - y) ** 2))),
    }


def train(root, epochs, width, threads):
    torch.manual_seed(456133)
    torch.set_num_threads(threads)
    started = time.monotonic()
    x, y = data(root)
    valid = validation(root)
    net = Scaled(width).to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(net.parameters(), lr=0.0025)
    decay = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00010)
    print(
        "examples", len(x), "loaded", round(time.monotonic() - started, 2), flush=True
    )
    path = root / "scale/continuous.npz"
    if path.exists():
        raise FileExistsError(path)
    best = float("inf")
    history = []
    for epoch in range(1, epochs + 1):
        t = time.monotonic()
        net.train()
        for ids in torch.randperm(len(x)).split(1024):
            raw = x.index_select(0, ids)
            meta = y.index_select(0, ids)
            value = loss(net(raw, meta[:, :4]), meta[:, 4])
            opt.zero_grad(set_to_none=True)
            value.backward()
            opt.step()
        decay.step()
        net.eval()
        st = stats(net, valid)
        history.append(
            {"epoch": epoch, "seconds": round(time.monotonic() - t, 2), **st}
        )
        print(history[-1], flush=True)
        if st["bce"] < best:
            best, chosen = st["bce"], epoch
            record(path, net)
    save_json(
        path.with_suffix(".json"),
        {
            "model": digest(path),
            "width": width,
            "size": CONTEXT,
            "training": digest(root / "scale/train/manifest.json"),
            "validation": digest(root / "validation/manifest.json"),
            "chosen": chosen,
            "history": history,
            "torch": str(torch.__version__),
            "threads": threads,
            "elapsed": time.monotonic() - started,
        },
    )
    replay = stats(load(root), valid)
    if (
        replay["errors"] != history[chosen - 1]["errors"]
        or abs(replay["bce"] - best) > 1e-6
    ):
        raise ValueError("reloaded continuous model does not match")
    print("chosen", chosen, replay)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--width", type=int, default=24)
    p.add_argument("--threads", type=int, default=3)
    a = p.parse_args()
    train(a.root, a.epochs, a.width, a.threads)
