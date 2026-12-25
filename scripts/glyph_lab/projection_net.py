"""Query a local coverage model from 13 images and two surrogate renderers.

Compare learned attention over the source images to a fixed-order estimator
and to the calibrated raster baseline on identical validation pixels.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from anchor_net import (
    BASE,
    Sensor,
    W,
    candidate_sites,
    capture,
    cost,
    outputs,
    predict,
    scores,
)
from anchor_net import D as OLD
from comparison import read
from metrics import save_json
from phase import record
from prepare import digest
from projection_data import (
    FIELD,
    GROUP,
    QUERY,
    SOURCES,
    TRAINING,
    VALIDATION,
    WIDTH,
    D,
    data,
    features,
    folder,
    probes,
)
from rescan_data import proposal
from single_precision import frozen
from torch import nn

MODELS = {"ordered": 366414, "attention": 366457}
EPOCHS = 24
VIEWS = ("anchor", *MODELS, "ensemble", "blend", "prior", "attention_mix")
Q = BASE + QUERY
M = len(SOURCES)


class Projector(nn.Module):
    def __init__(self, mode):
        super().__init__()
        if mode not in MODELS:
            raise ValueError("unexpected projector")
        self.ordered = mode == "ordered"
        if self.ordered:
            size = D
        else:
            self.hidden = nn.Sequential(
                nn.Linear(W + FIELD + Q, 48), nn.SiLU(), nn.Linear(48, 32), nn.SiLU()
            )
            self.weight = nn.Linear(32, 4)
            size = Q + 32 * 3
        self.head = nn.Sequential(
            nn.Linear(size, 128),
            nn.SiLU(),
            nn.Linear(128, 64),
            nn.SiLU(),
            nn.Linear(64, 32),
            nn.SiLU(),
            nn.Linear(32, 3),
        )
        nn.init.zeros_(self.head[-1].bias)

    def forward(self, x):
        n = len(x)
        z = x[:, 0]
        if not self.ordered:
            global_info = torch.cat((x[:, :BASE], x[:, OLD : OLD + QUERY]), dim=1)
            a = x[:, BASE:OLD].reshape(n, M, W)
            b = x[:, OLD + QUERY :].reshape(n, M, FIELD)
            hidden = self.hidden(
                torch.cat((global_info[:, None, :].expand(-1, M, -1), a, b), dim=2)
            )
            w = self.weight(hidden).softmax(dim=1)
            attn = (w[:, :, :, None] * hidden.reshape(n, M, 4, 8)).sum(1).reshape(n, 32)
            x = torch.cat((global_info, attn, hidden.amax(1), hidden.mean(1)), dim=1)
        residual, temp, coverage = self.head(x).unbind(1)
        return z * (1 + 0.55 * temp.tanh()) + residual, coverage


def cache(root, key):
    return root / GROUP / f"{key}.npz"


def config(root, key):
    return {
        "arch": key,
        "seed": MODELS[key],
        "epochs": EPOCHS,
        "columns": D,
        "datasets": [
            digest(folder(root, k) / "data.json") for k in (TRAINING, VALIDATION)
        ],
    }


def fit(root, key):
    start = monotonic()
    dest = cache(root, key)
    if dest.exists():
        raise FileExistsError(dest)
    valid = np.array(data(root, VALIDATION), dtype=np.float32)
    x = valid[:, :D].copy()
    rows = torch.from_numpy(data(root, TRAINING))
    params = config(root, key)
    torch.manual_seed(MODELS[key])
    net = Projector(key)
    opt = torch.optim.AdamW(net.parameters(), lr=0.0022, weight_decay=0.01)
    anneal = torch.optim.lr_scheduler.CosineAnnealingLR(opt, EPOCHS, eta_min=0.00009)
    history = []
    for epoch in range(1, EPOCHS + 1):
        net.train()
        for j in torch.randperm(len(rows)).split(3072):
            sample = rows[j].float()
            weight = 1 + 1.6 * sample[:, D + 1]
            loss = cost(net(sample[:, :D]), sample[:, D], weight)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
        anneal.step()
        result = scores(predict(net.eval(), x), valid)
        if not history or result["criterion"] < min(r["criterion"] for r in history):
            record(dest, net)
        history.append({"epoch": epoch, **result})
        print(
            key,
            epoch,
            result["misses"],
            result["critical"],
            round(result["criterion"], 6),
            round(monotonic() - start, 1),
            flush=True,
        )
    save_json(
        dest.with_suffix(".json"),
        {
            "config": params,
            "history": history,
            "weights": digest(dest),
            "winner": min(history, key=lambda r: r["criterion"])["epoch"],
        },
    )


def load(root, key):
    file = cache(root, key)
    spec = read(file.with_suffix(".json"))
    if (
        spec["config"] != config(root, key)
        or spec["weights"] != digest(file)
        or spec["winner"] != min(spec["history"], key=lambda r: r["criterion"])["epoch"]
    ):
        raise ValueError("changed projection model")
    net = Projector(key)
    with np.load(file, allow_pickle=False) as f:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in f.items()})
    return net.eval()


def stamp(root):
    return {
        "training": {k: digest(cache(root, k).with_suffix(".json")) for k in MODELS},
        "anchors": digest(root / "anchors" / "fit.json"),
        "seed": frozen(root, "mj"),
    }


def values(prior, nets, x):
    base = outputs(prior.nets, x[:, :OLD])[prior.method]
    p = {k: predict(net, x) for k, net in nets.items()}
    mean = 0.5 * (p["ordered"] + p["attention"])
    return {
        "anchor": base,
        **p,
        "prior": x[:, 0].astype(np.float32),
        "ensemble": mean,
        "blend": 0.5 * (base + mean),
        "attention_mix": 0.5 * (base + p["attention"]),
    }


def select(root):
    valid = np.array(data(root, VALIDATION), dtype=np.float32)
    forecasts = values(
        Sensor(root), {k: load(root, k) for k in MODELS}, valid[:, :D].copy()
    )
    results = {k: scores(v, valid) for k, v in forecasts.items()}
    original = read(root / "anchors" / "fit.json")
    for k in ("prior", "anchor"):
        ref = original["scores"]["prior" if k == "prior" else original["chosen"]]
        if results[k]["by_size"] != ref["by_size"]:
            raise ValueError("changed validation population")
    for k in MODELS:
        doc = read(cache(root, k).with_suffix(".json"))
        if results[k]["by_size"] != doc["history"][doc["winner"] - 1]["by_size"]:
            raise ValueError("changed model on reload")
    best = min(VIEWS, key=lambda x: results[x]["criterion"])
    save_json(
        root / GROUP / "fit.json",
        {"config": stamp(root), "chosen": best, "scores": results},
    )
    for k in VIEWS:
        print(k, results[k]["misses"], results[k]["critical"], results[k]["criterion"])
    print("selected", best)


class Raster:
    def __init__(self, root):
        self.root = root
        self.anchor = Sensor(root)
        self.nets = {k: load(root, k) for k in MODELS}
        self.seed = frozen(root, "mj")
        info = read(root / GROUP / "fit.json")
        self.name = info["chosen"]
        if info["config"] != stamp(root) or self.name != min(
            VIEWS, key=lambda x: info["scores"][x]["criterion"]
        ):
            raise ValueError("unexpected readout")

    def estimate(self, x):
        return values(self.anchor, self.nets, x)[self.name]

    def update(self, obs, logits, *, initial=None):
        n = len(obs[512])
        if not n or any(v.shape != (n, s, s) for s, v in logits.items()):
            raise ValueError("unaligned query")
        out = {s: np.empty_like(v, dtype="<f2") for s, v in logits.items()}
        for j in range(0, n, WIDTH):
            sl = slice(j, j + WIDTH)
            raw = obs[512][sl]
            grid = capture({s: v[sl] for s, v in obs.items()})
            source = (
                {"side": initial["side"], "paths": initial["paths"][sl]}
                if initial
                else None
            )
            batch = proposal(self.root, raw, initial=source, method=self.seed)
            cube = probes(batch, tuple(logits))
            for s, prior in logits.items():
                z = prior[sl].astype(np.float32)
                idx, around, _ = candidate_sites(z, s)
                x = features(raw, z, grid, cube, s, idx, around)
                z[idx] = self.estimate(x)
                if not np.isfinite(z).all():
                    raise ValueError("invalid new query")
                out[s][sl] = np.clip(z, -15.0, 15.0)
        return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("mode", choices=(*MODELS, "select"))
    p.add_argument("--threads", type=int, default=1)
    a = p.parse_args()
    torch.set_num_threads(a.threads)
    if a.mode == "select":
        select(a.root)
    else:
        fit(a.root, a.mode)
