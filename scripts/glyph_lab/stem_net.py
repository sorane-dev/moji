"""A local, translation-equivariant location likelihood for a stroke centre.

A head scores each possible displacement through the same narrow crop.
Neither the displacement index nor the ordinal position along the stroke is
available to it. Train on MJ profiles, then aggregate likelihoods along entire
alternative lines. Retain the intact, tilted reference cases in peer testing.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from metrics import save_json
from phase import record
from prepare import digest
from stem_data import FRACTIONS, PROBES, ROOT, STEP, WIDTH, WINDOW, dataset
from torch import nn

VIEWS = {"pair": 348532, "guide": 348547}
EPOCHS = 12
STRIP = 24
RANGE = (WIDTH - STRIP) // 2
DIST = np.arange(-RANGE, RANGE + 1, dtype=np.float32) * STEP
BATCH = 128


def labels(info):
    if info.shape[1] != 10:
        raise ValueError("need true centre labels")
    a, b, x, y = info[:, 5:9].T
    return ((x - (a + b) / 2)[:, None] + (y - x)[:, None] * FRACTIONS).astype(
        np.float32
    )


def strips(data):
    if data.dtype != np.uint8 or data.shape[1:] != (PROBES, 2, WIDTH, WINDOW):
        raise ValueError("invalid profile array")
    # Share one model over the nine stations of a line. Include normal
    # and longitudinal neighbourhoods but no other stations.
    x = torch.from_numpy(np.array(data, copy=True)).float().mul_(1 / 255)
    y = torch.stack([z.mean(-1) for z in x.split((2, 3, 2), dim=-1)], dim=3)
    return y.reshape(len(x), PROBES, 6, WIDTH)


class Centre(nn.Module):
    def __init__(self, key):
        super().__init__()
        self.channels = {"pair": 6, "guide": 3}[key]
        self.net = nn.Sequential(
            nn.Linear(self.channels * STRIP + 1, 32),
            nn.SiLU(),
            nn.Linear(32, 16),
            nn.SiLU(),
            nn.Linear(16, 1),
        )

    def forward(self, profiles, axis):
        n = len(profiles)
        x = profiles[:, :, : self.channels].unfold(-1, STRIP, 1).transpose(2, 3)
        x = x.reshape(n, PROBES, len(DIST), -1)
        h = axis.reshape(n, 1, 1, 1).expand(n, PROBES, len(DIST), 1)
        return self.net(torch.cat([x, h], 3)).squeeze(-1)


def objective(logits, truth):
    target = torch.softmax(
        -0.5 * ((truth[:, :, None] - torch.from_numpy(DIST)) / 0.8) ** 2, 2
    )
    loss = -(target * logits.log_softmax(2)).sum(2)
    return loss.mean()


@torch.inference_mode()
def predict(net, raw, info):
    if info.shape != (len(raw), 7):
        raise ValueError("labels must be stripped before inference")
    out = []
    for j in range(0, len(raw), BATCH):
        x = strips(raw[j : j + BATCH])
        axis = torch.from_numpy(info[j : j + len(x), 2].copy()).float()
        out.append(net(x, axis).log_softmax(-1).numpy())
    return np.concatenate(out)


def location_stats(scores, truth):
    values = DIST[scores.argmax(2)]
    error = np.abs(values - truth)
    return {
        "loss": float(objective(torch.from_numpy(scores), torch.from_numpy(truth))),
        "median": float(np.median(error)),
        "within2": float((error <= 2).mean()),
        "median_line": float(
            np.median(abs(np.median(values, axis=1) - np.median(truth, axis=1)))
        ),
    }


def signature(root, key):
    return {
        "mode": key,
        "seed": VIEWS[key],
        "epochs": EPOCHS,
        "batch": BATCH,
        "width": STRIP,
        "manifests": {
            part: digest(root / ROOT / part / "data.json")
            for part in ("train", "validation")
        },
    }


def train(root, key):
    start = monotonic()
    torch.manual_seed(VIEWS[key])
    raw, info, valid, _ = dataset(root, "train")
    vx, vi, vok, _ = dataset(root, "validation")
    vi = vi[vok]
    vx = vx[vok]
    target = torch.from_numpy(labels(info))
    axis = torch.from_numpy(info[:, 2].copy()).float()
    config = signature(root, key)
    dest = root / ROOT / key
    dest.mkdir(exist_ok=False)
    path = dest / "model.npz"
    net = Centre(key)
    opt = torch.optim.AdamW(net.parameters(), lr=0.004)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, EPOCHS, eta_min=0.00012)
    best = np.inf
    rng = np.random.default_rng(VIEWS[key])
    history = []
    for epoch in range(EPOCHS):
        net.train()
        ids = rng.permutation(np.flatnonzero(valid))
        for i in range(0, len(ids), BATCH):
            k = ids[i : i + BATCH]
            x = strips(raw[k])
            y = target[k]
            # A registration error may move the external guide by a few
            # pixels relative to the KAGE context. Preserve the target.
            if key == "pair":
                shift = torch.randint(-3, 4, (len(k), 1, 1, 1))
                shift *= torch.rand(len(k), 1, 1, 1) < 0.32
                index = (torch.arange(WIDTH)[None, None, None, :] + shift).clamp(
                    0, WIDTH - 1
                )
                x[:, :, :3] = x[:, :, :3].gather(-1, index.expand(-1, PROBES, 3, -1))
            score = objective(net(x, axis[k]), y)
            opt.zero_grad(set_to_none=True)
            score.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
        sched.step()
        value = location_stats(predict(net.eval(), vx, vi[:, :7]), labels(vi))
        if value["loss"] < best:
            best = value["loss"]
            chosen = epoch + 1
            record(path, net)
        history.append(value)
        print(key, epoch + 1, round(monotonic() - start, 2), value, flush=True)
    save_json(
        dest / "fit.json",
        {
            "config": config,
            "model": digest(path),
            "chosen": chosen,
            "validation": history,
        },
    )


def load(root, key):
    dest = root / ROOT / key
    model = read(dest / "fit.json")
    path = dest / "model.npz"
    if model["config"] != signature(root, key) or model["model"] != digest(path):
        raise ValueError("changed stroke centre model")
    net = Centre(key)
    with np.load(path, allow_pickle=False) as z:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in z.items()})
    return net.eval()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("view", choices=VIEWS)
    a = p.parse_args()
    torch.set_num_threads(1)
    train(a.root, a.view)
