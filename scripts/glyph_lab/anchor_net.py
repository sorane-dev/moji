"""Calibrate the single-image prediction against the other twelve rasters.

The residual network shares an encoder among measurements at different
resolutions. Its competitor has a fixed order for all observations. Compare
per-site likelihoods and conditional error rates before touching any outlines.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from anchor_data import (
    BATCH,
    CAL,
    SOURCES,
    candidate_sites,
    capture,
    path,
    read_sites,
    signals,
    signature,
)
from comparison import read
from metrics import save_json
from phase import record
from prepare import digest
from torch import nn
from torch.nn import functional as F

ARCH = {"shared": 7733, "ordered": 7745}
VIEWS = ("prior", *ARCH, "both", "gentle")
W = 27
BASE = 22
D = BASE + len(SOURCES) * W
EPOCHS = 22


class Residual(nn.Module):
    def __init__(self, mode):
        super().__init__()
        self.mode = mode
        if mode == "shared":
            self.local = nn.Sequential(
                nn.Linear(W + BASE, 32), nn.SiLU(), nn.Linear(32, 24), nn.SiLU()
            )
            start = BASE + 48
        elif mode == "ordered":
            start = D
        else:
            raise ValueError("unknown estimator")
        self.read = nn.Sequential(
            nn.Linear(start, 96),
            nn.SiLU(),
            nn.Linear(96, 64),
            nn.SiLU(),
            nn.Linear(64, 24),
            nn.SiLU(),
            nn.Linear(24, 3),
        )
        nn.init.zeros_(self.read[-1].bias)

    def forward(self, v):
        z = v[:, 0]
        if self.mode == "shared":
            measured = v[:, BASE:].reshape(len(v), len(SOURCES), W)
            global_data = v[:, :BASE]
            cue = torch.cat(
                (measured, global_data[:, None, :].expand(-1, len(SOURCES), -1)), 2
            )
            hidden = self.local(cue)
            v = torch.cat([global_data, hidden.amax(1), hidden.mean(1)], 1)
        delta, temp, raw = self.read(v).unbind(1)
        return z * (1 + 0.5 * temp.tanh()) + delta, raw


def cost(output, y, weight):
    logit, gray = output
    truth = (y >= 128).float()
    entropy = F.binary_cross_entropy_with_logits(logit, truth, reduction="none")
    detail = F.smooth_l1_loss(gray, torch.asinh(y - 127.5), beta=0.3, reduction="none")
    return ((entropy + 0.1 * detail) * weight).mean()


@torch.inference_mode()
def predict(net, x):
    if not len(x):
        return np.empty(0, np.float32)
    return torch.cat(
        [net(z.float())[0] for z in torch.from_numpy(x).split(4096)]
    ).numpy()


def scores(logit, rows):
    y = rows[:, -3] >= 128
    chosen = rows[:, -2] > 0
    misses = (logit >= 0) != y
    loss = np.logaddexp(0, np.where(y, -logit, logit))
    grade = 0.0
    groups = {}
    for s in CAL:
        keep = rows[:, -1] == s
        critical = keep & chosen
        if not critical.any():
            raise ValueError("missing validation cases")
        groups[str(s)] = [int(misses[keep].sum()), int(misses[critical].sum())]
        grade += float(loss[keep].mean()) / len(CAL)
    value = grade + 0.45 * float(loss[chosen].mean())
    return {
        "misses": int(misses.sum()),
        "critical": int(misses[chosen].sum()),
        "n": len(rows),
        "sites": int(chosen.sum()),
        "by_size": groups,
        "criterion": value,
    }


def model_path(root, mode):
    return root / f"anchors/{mode}.npz"


def state(root, mode):
    return {
        "data": signature(root),
        "seed": ARCH[mode],
        "model": mode,
        "fit": digest(path(root, "cal_train") / "data.json"),
        "validation": digest(path(root, "cal_validation") / "data.json"),
    }


def train(root, mode):
    start = monotonic()
    location = model_path(root, mode)
    if location.exists():
        raise FileExistsError(location)
    valid = np.asarray(read_sites(root, "cal_validation"), np.float32)
    features = valid[:, :D].copy()
    rows = torch.from_numpy(read_sites(root, "cal_train"))
    if rows.shape[1] != D + 3:
        raise ValueError("unexpected sensor layout")
    print(mode, "baseline", scores(features[:, 0], valid), flush=True)
    spec = state(root, mode)
    torch.manual_seed(ARCH[mode])
    net = Residual(mode)
    opt = torch.optim.AdamW(net.parameters(), lr=0.0021, weight_decay=0.012)
    anneal = torch.optim.lr_scheduler.CosineAnnealingLR(opt, EPOCHS, eta_min=0.0001)
    history = []
    for e in range(1, EPOCHS + 1):
        net.train()
        for idx in torch.randperm(len(rows)).split(3072):
            x = rows[idx].float()
            weight = 1.0 + 1.5 * x[:, D + 1]
            v = cost(net(x[:, :D]), x[:, D], weight)
            opt.zero_grad(set_to_none=True)
            v.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
        anneal.step()
        evals = scores(predict(net.eval(), features), valid)
        if not history or evals["criterion"] < min(d["criterion"] for d in history):
            record(location, net)
        history.append({"epoch": e, **evals})
        print(
            mode,
            e,
            round(monotonic() - start, 1),
            evals["misses"],
            evals["critical"],
            round(evals["criterion"], 5),
            flush=True,
        )
    save_json(
        location.with_suffix(".json"),
        {
            "config": spec,
            "history": history,
            "winner": min(history, key=lambda x: x["criterion"])["epoch"],
            "weights": digest(location),
        },
    )


def load(root, key):
    p = model_path(root, key)
    info = read(p.with_suffix(".json"))
    if (
        info["config"] != state(root, key)
        or info["weights"] != digest(p)
        or info["winner"] != min(info["history"], key=lambda x: x["criterion"])["epoch"]
    ):
        raise ValueError("changed scale residual model")
    net = Residual(key)
    with np.load(p, allow_pickle=False) as source:
        net.load_state_dict({k: torch.from_numpy(x) for k, x in source.items()})
    return net.eval()


def outputs(nets, features):
    prior = features[:, 0].astype(np.float32)
    result = {k: predict(net, features) for k, net in nets.items()}
    combined = (result["shared"] + result["ordered"]) * 0.5
    return {
        "prior": prior,
        **result,
        "both": combined,
        "gentle": 0.5 * (combined + prior),
    }


def stamp(root):
    return {k: digest(model_path(root, k).with_suffix(".json")) for k in ARCH}


def select(root):
    data = np.asarray(read_sites(root, "cal_validation"), np.float32)
    predictions = outputs({k: load(root, k) for k in ARCH}, data[:, :D].copy())
    results = {k: scores(v, data) for k, v in predictions.items()}
    for k in ARCH:
        log = read(model_path(root, k).with_suffix(".json"))
        if results[k]["critical"] != log["history"][log["winner"] - 1]["critical"]:
            raise ValueError("reload changed signs")
    best = min(VIEWS, key=lambda k: results[k]["criterion"])
    save_json(
        root / "anchors/fit.json",
        {"trained": stamp(root), "scores": results, "chosen": best},
    )
    print(
        best,
        {
            k: (v["misses"], v["critical"], round(v["criterion"], 5))
            for k, v in results.items()
        },
        flush=True,
    )


class Sensor:
    def __init__(self, root):
        self.nets = {k: load(root, k) for k in ARCH}
        meta = read(root / "anchors/fit.json")
        self.method = meta["chosen"]
        if meta["trained"] != stamp(root) or self.method != min(
            VIEWS, key=lambda k: meta["scores"][k]["criterion"]
        ):
            raise ValueError("unexpected anchor selection")

    def update(self, obs, logits):
        n = len(obs[512])
        if any(v.shape != (n, s, s) for s, v in logits.items()):
            raise ValueError("incompatible forecast shape")
        result = {s: np.empty_like(v, dtype="<f2") for s, v in logits.items()}
        for i in range(0, n, BATCH):
            sl = slice(i, i + BATCH)
            grid = capture({s: x[sl] for s, x in obs.items()})
            for s, q in logits.items():
                z = q[sl].astype(np.float32)
                idx, local, _ = candidate_sites(z, s)
                features = signals(z, grid, s, idx, local)
                z[idx] = outputs(self.nets, features)[self.method]
                if not np.isfinite(z).all():
                    raise ValueError("invalid forecast")
                result[s][sl] = np.clip(z, -15.0, 15.0)
        return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("method", choices=(*ARCH, "select"))
    args = p.parse_args()
    torch.set_num_threads(1)
    if args.method == "select":
        select(args.root)
    else:
        train(args.root, args.method)
