"""Fine-tune the scale-conditioned raster models on training peers.

Recompute all validation predictions from serialized float weights before
selecting the blend. Retain the old model as a fixed option. Runtime
selection requires neither character IDs nor an original font file.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from anchor_net import cost, predict, scores
from comparison import read
from font_projection_data import GROUP, PARTS, PRIOR, D, table
from metrics import save_json
from phase import record
from prepare import digest
from projection_net import MODELS, Projector, Raster
from projection_net import load as original

EPOCHS = 12
BATCH = 2048
LR = 0.00024
SEEDS = {"attention": 548011, "ordered": 548021}
VIEWS = ("prior", "attention", "ordered", "mean")
TRUST = (0.25, 0.50, 0.75, 1.0)


def config(root):
    return {
        "base": digest(root / PRIOR / "fit.json"),
        "data": [digest(root / GROUP / p / "index.json") for p in PARTS],
        "epochs": EPOCHS,
        "batch": BATCH,
        "lr": LR,
        "seeds": SEEDS,
        "version": 1,
    }


def filename(root, method):
    return root / GROUP / f"{method}.npz"


def fit(root, method):
    path = filename(root, method)
    if path.exists():
        raise FileExistsError(path)
    start = monotonic()
    train = torch.from_numpy(table(root, "fit"))
    validation = np.array(table(root, "validation"), dtype=np.float32)
    x = validation[:, :D].copy()
    torch.manual_seed(SEEDS[method])
    net = original(root, method)
    opt = torch.optim.AdamW(net.parameters(), lr=LR, weight_decay=0.025)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(
        opt, EPOCHS, eta_min=LR * 0.04
    )
    history = []
    best = np.inf
    for epoch in range(1, EPOCHS + 1):
        net.train()
        for j in torch.randperm(len(train)).split(BATCH):
            batch = train[j].float()
            loss = cost(net(batch[:, :D]), batch[:, D], 1 + 1.6 * batch[:, D + 1])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
        schedule.step()
        result = scores(predict(net.eval(), x), validation)
        if result["criterion"] < best:
            best = result["criterion"]
            chosen = epoch
            record(path, net)
        history.append(result)
        print(
            method,
            epoch,
            result["misses"],
            result["critical"],
            round(result["criterion"], 6),
            round(monotonic() - start, 2),
            flush=True,
        )
    save_json(
        path.with_suffix(".json"),
        {
            "method": method,
            "inputs": config(root),
            "file": digest(path),
            "history": history,
            "chosen": chosen,
        },
    )


def restore(root, method):
    p = filename(root, method)
    m = read(p.with_suffix(".json"))
    if m["inputs"] != config(root) or m["method"] != method or m["file"] != digest(p):
        raise ValueError("domain model changed")
    net = Projector(method)
    with np.load(p, allow_pickle=False) as f:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in f.items()})
    return net.eval()


def signature(root):
    return {
        "config": config(root),
        "models": {k: digest(filename(root, k).with_suffix(".json")) for k in MODELS},
        "views": list(VIEWS),
        "weights": list(TRUST),
    }


def alternatives(prior, nets, x):
    options = {k: predict(v, x) for k, v in nets.items()}
    return {"prior": prior, **options, "mean": np.mean(list(options.values()), axis=0)}


def mixture(options, view, weight):
    return (1.0 - weight) * options["prior"] + weight * options[view]


def best(results):
    keys = [(v, w) for v in VIEWS for w in ((0.0,) if v == "prior" else TRUST)]
    if [(r["view"], r["weight"]) for r in results] != keys:
        raise ValueError("incomplete calibration sweep")
    eligible = [
        r
        for r in results
        if r["critical"] <= results[0]["critical"]
        and r["misses"] <= results[0]["misses"]
    ]
    return min(eligible, key=lambda r: r["criterion"])


def select(root):
    validation = np.array(table(root, "validation"), dtype=np.float32)
    x = validation[:, :D].copy()
    options = alternatives(
        Raster(root).estimate(x), {k: restore(root, k) for k in MODELS}, x
    )
    for key in MODELS:
        m = read(filename(root, key).with_suffix(".json"))
        result = scores(options[key], validation)
        if result != m["history"][m["chosen"] - 1]:
            raise ValueError("predictions changed after reload")
    results = []
    for view in VIEWS:
        for w in (0.0,) if view == "prior" else TRUST:
            result = scores(mixture(options, view, w), validation)
            results.append({**result, "view": view, "weight": w})
            print(
                view,
                w,
                result["misses"],
                result["critical"],
                round(result["criterion"], 6),
                flush=True,
            )
    chosen = best(results)
    save_json(
        root / GROUP / "fit.json",
        {"signature": signature(root), "chosen": chosen, "scores": results},
    )
    print("choice", chosen["view"], chosen["weight"], flush=True)


class Adapted(Raster):
    def __init__(self, root):
        super().__init__(root)
        m = read(root / GROUP / "fit.json")
        if m["signature"] != signature(root) or m["chosen"] != best(m["scores"]):
            raise ValueError("changed domain readout")
        self.choice = m["chosen"]
        self.fitted = {k: restore(root, k) for k in MODELS}

    def estimate(self, x):
        before = super().estimate(x)
        out = alternatives(before, self.fitted, x)
        return mixture(out, self.choice["view"], self.choice["weight"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("phase", choices=(*MODELS, "select"))
    args = p.parse_args()
    torch.set_num_threads(1)
    if args.phase == "select":
        select(args.root)
    else:
        fit(args.root, args.phase)
