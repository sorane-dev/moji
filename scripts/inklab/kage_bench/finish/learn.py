"""Fit a small, separate contour head for each role and type design.

A head outputs the offsets of each discontinuity and a curve between each
pair of discontinuities. Each curve is observed relative to *its own chord*
so a very short beak and a long shank are supervised independently. The
mode, censoring bounds and normalization are all training-set statistics.
"""

import json
from argparse import ArgumentParser
from collections import Counter

import numpy as np
from sources import hash_of

from .pairs import STYLES, group
from .reference import HOME

F = 53
SEED = 26415
HIDDEN = (64, 48)


def encode(a, k, n):
    # Refer each knot to the end along the axis and to the continuation
    # of the incoming stroke across it. Retain the two true side tangents.
    f = a["feat"]
    slope = (f[:, [5, 7]] / f[:, [4, 6]].clip(0.38)).mean(1)
    nodes = a["sharp"][:, :n, :2].copy()
    if k == 1:
        # The incoming tangent on a short stroke may still belong to
        # its head. Use the definition's endpoint as the lateral datum.
        # Predict the width of the release separately from where it lands.
        nodes[:, 1:, 1] = np.diff(nodes[:, :, 1], axis=1)
        nodes[:, 0, 1] += (a["x"][:, 3] - f[:, 2]) * slope - a["x"][:, 8]
    else:
        nodes[:, :, 1] -= slope[:, None] * nodes[:, :, 0]
    nodes[:, :, 0] -= f[:, 2, None]
    spans = a["spans"][:, : n + 1]
    return np.column_stack(
        [nodes.reshape(len(f), -1), a["runs"], spans.reshape(len(f), -1)]
    ).astype("f")


def heads(data, kind, n=None):
    t = data["tag"]
    site = t[:, 2] == min(kind, 3)
    if kind >= 3:
        # A bowed shank, e.g. 力, is not a vertical stroke such as 丁.
        site &= (np.abs(data["x"][:, 5:7]).max(1) > 0.035) == (kind == 4)
    if n is None:
        n = int(Counter(t[site & (t[:, 1] == 0), 4]).most_common(1)[0][0])
    have = site & (t[:, 4] == n) & (data["spans"][:, 0, :].any(1))
    # Keep the modal distribution of straight runs for this design,
    # independent of the unseen set. A less common contour is *not*
    # removed from the final trial of rendered characters.
    return n, have, encode(data, kind, n)


def arrays(layer):
    return {
        "weight": layer.weight.detach().cpu().numpy().tolist(),
        "bias": layer.bias.detach().cpu().numpy().tolist(),
    }


def fit(data, k, device, epochs, verbose):
    import cool
    import torch
    from blocks import seed_all
    from torch import nn

    seed_all(SEED + k)
    t = data["tag"]
    n, valid, y = heads(data, k)
    x = data["x"]
    assert 2 <= n <= 4 and x.shape[1] == F
    runs = data["runs"] > 0
    typical = runs[valid & (t[:, 1] == 0)].mean(0) > 0.50
    valid &= (runs == typical).all(1)
    train = valid & (t[:, 1] == 0)
    dev = valid & (t[:, 1] == 1)
    offset = x[train].mean(0, dtype="d").astype("f")
    scale = x[train].std(0, dtype="d").clip(0.05).astype("f")
    lo, p10, center, p90, hi = np.quantile(
        y[train], [0.01, 0.10, 0.50, 0.90, 0.99], axis=0
    ).astype("f")
    floor = np.r_[
        np.full(2 * n + 2, 2.5), np.tile([0.0028] * 6 + [0.018] * 10, n + 1)
    ].astype("f")
    std = np.maximum((p90 - p10) / 2.56, floor)
    # Strong fixed-cap control. Use the median for the requested weight,
    # plus the same seams, angle compensation and checks as the network.
    fixed = []
    for w in (-1, 0, 1):
        rows = train & (x[:, 0] == w)
        fixed.append(np.median(y[rows], axis=0) if rows.any() else center)
    fixed = np.array(fixed)
    weights = np.concatenate(
        [
            np.full(2 * n + 2, 0.54 / (2 * n + 2)),
            np.tile([0.30 / (6 * (n + 1))] * 6 + [0.16 / (10 * (n + 1))] * 10, n + 1),
        ]
    )
    weights = weights * np.minimum(1.0, (0.1 + (p90 - p10) / floor) / 1.75)
    weights /= weights.sum()

    def tensor(q):
        return torch.as_tensor(q, dtype=torch.float32, device=device)

    def batch(mask):
        return tensor(((x[mask] - offset) / scale).clip(-4, 4)), tensor(
            (np.clip(y[mask], lo, hi) - center) / std
        )

    a, b = batch(train)
    u, v = batch(dev)
    ctrl = tensor((fixed[x[dev, 0].astype("i") + 1] - center) / std)
    weight = tensor(weights)
    ctrl_score = float(((ctrl - v).abs() @ weight).mean())
    model = nn.Sequential(
        nn.Linear(F, HIDDEN[0]),
        nn.SiLU(),
        nn.Dropout(0.045),
        nn.Linear(*HIDDEN),
        nn.SiLU(),
        nn.Linear(HIDDEN[1], b.shape[1]),
    ).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=0.003, weight_decay=0.008)
    plan = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.0002)
    top = None
    log = []
    for ep in range(epochs):
        model.train()
        for ids in torch.randperm(len(a), device=device).split(512):
            opt.zero_grad(set_to_none=True)
            diff = model(a[ids]) - b[ids]
            loss = ((diff.square() + 0.12**2).sqrt() @ weight).mean()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 0.55)
            opt.step()
            cool.pace(device)
        plan.step()
        with torch.no_grad():
            model.eval()
            error = torch.cat(
                [
                    (model(batch) - truth).abs() @ weight
                    for batch, truth in zip(u.split(1024), v.split(1024), strict=True)
                ]
            )
            cool.pace(device)
            score = float(error.mean())
        log.append(score)
        if top is None or score < top[0]:
            top = (
                score,
                ep + 1,
                [arrays(m) for m in model if isinstance(m, nn.Linear)],
            )
        if verbose and ep % 20 == 0:
            print(k, ep, score, flush=True)
    score, chosen, layers = top
    print(
        k,
        "n",
        n,
        "train",
        train.sum(),
        "val",
        dev.sum(),
        "fixed",
        round(ctrl_score, 4),
        "fit",
        round(score, 4),
        "epoch",
        chosen,
        flush=True,
    )
    head = {
        "knots": n,
        "runs": typical.tolist(),
        "offset": offset.tolist(),
        "scale": scale.tolist(),
        "center": center.tolist(),
        "std": std.tolist(),
        "lo": lo.tolist(),
        "hi": hi.tolist(),
        "fixed": fixed.tolist(),
        "layers": layers,
    }
    record = {
        "mode": n,
        "runs": typical.tolist(),
        "training": int(train.sum()),
        "validation": int(dev.sum()),
        "fixed": ctrl_score,
        "best": score,
        "epoch": chosen,
        "history": log,
    }
    return head, record


def predict(head, x, fixed=False):
    if fixed:
        return np.asarray(head["fixed"], np.float32)[x[:, 0].astype("i") + 1]

    def get(name):
        return np.asarray(head[name], np.float32)

    z = ((x - get("offset")) / get("scale")).clip(-4, 4)
    for j, layer in enumerate(head["layers"]):
        z = z @ np.asarray(layer["weight"], "f").T + np.asarray(layer["bias"], "f")
        if j < 2:
            z = z / (1 + np.exp(-z))
    return np.clip(get("center") + get("std") * z, get("lo"), get("hi"))


def train(style, device, epochs, verbose):
    data = group(style)
    model = {"version": 3, "style": style, "heads": []}
    report = {
        "style": style,
        "epochs": epochs,
        "seed": SEED,
        "device": device,
        "heads": [],
        "source": {key: hash_of(HOME / (key + ".npz")) for key in STYLES[style]},
    }
    for k in range(5):
        head, metrics = fit(data, k, device, epochs, verbose)
        model["heads"].append(head)
        report["heads"].append(metrics)
    out = HOME / (style + ".json")
    out.write_text(json.dumps(model, allow_nan=False, separators=(",", ":")) + "\n")
    report["sha"] = hash_of(out)
    (HOME / (style + "-log.json")).write_text(json.dumps(report, indent=1) + "\n")
    print(style, report["sha"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--epochs", type=int, default=95)
    p.add_argument("--device", default="cpu")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("styles", nargs="+", choices=STYLES)
    args = p.parse_args()
    for style in args.styles:
        train(style, args.device, args.epochs, args.verbose)
