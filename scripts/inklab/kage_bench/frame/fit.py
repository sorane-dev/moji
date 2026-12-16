"""Learn the shape and reach of the two feet from paired enclosures.

Targets are measured from the BOTTOM EDGES of crossbars, not the
unobservable centers of a reference skeleton. Estimate one shape direction
for each hand & side with training profiles. Predict reach and shape gain
jointly for the pair. Equivalent medians are a matched constant control.
"""

import argparse
import json

import numpy as np

from .pairs import SPLITS
from .teacher import FRACTIONS, HOME

LABELS = ("noto300", "noto400", "noto500", "biz")
SEED = 72419
# Each control point has a fixed x at i/3 of the width. Thus x(t)=t.
T = FRACTIONS
BASIS = np.stack([(1 - T) ** 3, 3 * T * (1 - T) ** 2, 3 * T * T * (1 - T), T**3], 1)
FIELDS = 30


def load():
    items = []
    for i, k in enumerate(LABELS):
        with np.load(HOME / "pairs" / (k + ".npz")) as f:
            a = dict(f)
        x = a["x"]
        assert x.shape[1] == FIELDS
        x = np.column_stack((x, a["w"], np.full(len(x), int(i == 3))))
        items.append(
            {
                **{k: a[k] for k in ("target", "base", "k", "c", "index")},
                "x": x,
                "h": np.full(len(x), i),
            }
        )
    return {k: np.concatenate([v[k] for v in items]) for k in items[0]}


def prior(data):
    layers = []
    for idx in range(4):
        y = data["target"][(data["k"] == 0) & (data["h"] == idx)]
        level = y.mean(2)
        shape = np.median(y - level[..., None], axis=0)
        curve = shape @ np.linalg.pinv(BASIS.T)
        # One-sided overhangs at the start of an otherwise flat shelf are
        # measurement noise. Retain the direction found across examples.
        curve -= curve.mean(1, keepdims=True)
        layers.append(np.column_stack((np.median(level, axis=0), curve)))
    return np.array(layers)


def inputs(data, take):
    train = data["k"] == 0
    x = data["x"]
    mu = x[train].mean(axis=0)
    inv = 1.0 / np.maximum(0.1, x[train].std(axis=0))
    if take == "geometry":
        # Absolute placement, height and width, baseline offsets and weight.
        inv[8:FIELDS] = 0
    if take == "local":
        inv[12:FIELDS] = 0
    return mu, inv, np.clip((x - mu) * inv, -4, 4)


def infer(samples, net):
    a = np.clip((samples["x"] - net["center"]) * net["scale"], -4, 4)
    for layer in net["layers"]:
        a = a @ np.asarray(layer["weight"]).T + layer["bias"]
        if layer["activate"]:
            a = np.tanh(a)
    prior = np.asarray(net["prior"])[samples["h"]]
    height = prior[:, :, 0] + a[:, :2] * 4
    gain = np.clip(1.0 + a[:, 2:] * 0.25, 0.45, 1.65)
    return np.clip(height[..., None] + gain[..., None] * prior[:, :, 1:], 0.28, 28.0)


def solve(data, version, epochs):
    import torch
    from torch import nn
    from torch.nn import functional as F

    torch.set_num_threads(1)
    torch.manual_seed(SEED)
    torch.use_deterministic_algorithms(True)
    start = prior(data)
    mu, inv, x = inputs(data, version)

    def tensor(a):
        return torch.as_tensor(a, dtype=torch.float32)

    mask = data["k"]
    train = torch.where(torch.as_tensor(mask == 0))[0]
    val = torch.where(torch.as_tensor(mask == 1))[0]
    net = nn.Sequential(
        nn.Linear(x.shape[1], 32),
        nn.Tanh(),
        nn.Linear(32, 24),
        nn.Tanh(),
        nn.Linear(24, 4),
    )
    nn.init.zeros_(net[-1].weight)
    nn.init.zeros_(net[-1].bias)
    opt = torch.optim.AdamW(net.parameters(), lr=0.003, weight_decay=0.008)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00024)
    x = tensor(x)
    target = tensor(data["target"])
    centers = tensor(start[data["h"], :, 0])
    shape = tensor(start[data["h"], :, 1:] @ BASIS.T)
    best = None
    for epoch in range(epochs):

        def predict(i):
            adjust = net(x[i])
            size = centers[i] + adjust[:, :2] * 4
            gain = torch.clamp(1.0 + adjust[:, 2:] * 0.25, 0.45, 1.65)
            return size[:, :, None] + gain[:, :, None] * shape[i]

        net.train()
        for i in train[torch.randperm(len(train))].split(256):
            opt.zero_grad()
            err = predict(i) - target[i]

            def robust(a, beta):
                return F.smooth_l1_loss(a, torch.zeros_like(a), beta=beta)

            levels = err.mean(-1)
            loss = (
                robust(err, 1)
                + 0.18 * robust(levels[:, 0] - levels[:, 1], 0.8)
                + 0.6 * robust(err - levels[:, :, None], 0.2)
            )
            loss.backward()
            opt.step()
        scheduler.step()
        net.eval()
        with torch.no_grad():
            mae = float((predict(val) - target[val]).abs().mean())
            if best is None or mae < best[0]:
                layers = [
                    {
                        "weight": layer.weight.tolist(),
                        "bias": layer.bias.tolist(),
                        "activate": layer is not net[-1],
                    }
                    for layer in net
                    if isinstance(layer, nn.Linear)
                ]
                best = mae, epoch + 1, layers
    mae, epoch, layers = best
    print(version, "best", epoch, round(mae, 5), flush=True)
    result = {
        "version": 1,
        "prior": start.tolist(),
        "center": mu.tolist(),
        "scale": inv.tolist(),
        "layers": layers,
    }
    prediction = infer(data, result)[val] @ BASIS.T
    actual = np.abs(prediction - data["target"][val]).mean()
    assert abs(actual - mae) < 0.01, (actual, mae)
    return result


def read(name):
    return json.loads((HOME / (name + ".json")).read_bytes())


def predict(data):
    fixed = prior(data)[data["h"]]
    basis = fixed[:, :, :1] + fixed[:, :, 1:]
    return {
        "base": data["base"],
        "median": basis @ BASIS.T,
        **{k: infer(data, read(k)) @ BASIS.T for k in ("geometry", "local", "context")},
    }


def save(path, obj):
    path.write_text(
        json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        + "\n"
    )


def describe(data, group):
    estimates = predict(data)
    panel = {}
    for i, label in enumerate(LABELS):
        use = (data["k"] == SPLITS.index(group)) & (data["h"] == i)
        truth = data["target"][use]
        errors = {k: x[use] - truth for k, x in estimates.items()}
        err = np.stack([np.abs(diff).mean((1, 2)) for diff in errors.values()])
        letters = data["c"][use]
        diffs = np.diff(np.stack([e.mean(2) for e in errors.values()]), axis=2)
        with_issue = data["x"][use, 24] < 20.0
        low = err[:, with_issue].mean(1).tolist() if with_issue.any() else None
        panel[label] = {
            "columns": list(errors),
            "cases": len(truth),
            "chars": len(set(letters)),
            "mae": err.mean(axis=1).tolist(),
            "sideDifference": np.abs(diffs).mean((1, 2)).tolist(),
            "near": int(with_issue.sum()),
            "nearMae": low,
            "nImproved": int((err[-1] < err[0]).sum()),
        }
        print(group, label, len(truth), np.round(err.mean(1), 3), flush=True)
    return panel


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--epochs", type=int, default=110)
    p.add_argument("--evaluate", action="store_true")
    args = p.parse_args()
    records = load()
    if args.evaluate:
        save(
            HOME / "evaluated.json",
            {k: describe(records, k) for k in ("val", "test", "extra")},
        )
    else:
        for key in ["context", "geometry", "local"]:
            net = solve(records, key, args.epochs)
            save(HOME / (key + ".json"), net)
        save(HOME / "validation.json", describe(records, "val"))
