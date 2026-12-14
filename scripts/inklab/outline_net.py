"""Predict a field on the actual nodes of closed quadratic curves."""

import json
import numpy as np
import torch
from torch import nn
from blocks import load_weights
from outline_data import point_features, FAMILIES

SCALE = np.array([12, 12, 18, 18, 30, 30], "float32")


class NodeNet(nn.Module):
    def __init__(self, d=160):
        super().__init__()
        self.embed = nn.Sequential(
            nn.Linear(102 + len(FAMILIES), d), nn.SiLU(), nn.Linear(d, d), nn.SiLU()
        )
        self.message = nn.Sequential(nn.Linear(3 * d, d), nn.SiLU(), nn.Linear(d, d))
        self.readout = nn.Sequential(
            nn.Linear(d, d), nn.SiLU(), nn.Linear(d, d), nn.SiLU(), nn.Linear(d, 6)
        )

    def forward(self, x):
        # Predecessor, node, successor. Neighborhoods are cyclic within one contour.
        n = x.shape[0]
        hidden = self.embed(x)
        z = hidden[:, 1] + self.message(hidden.reshape(n, -1))
        return self.readout(z)


def normalize(v, face, mu, sd):
    style = np.zeros((len(v), len(FAMILIES)), "float32")
    style[:, face] = 2.0
    return np.hstack([((v.astype("float32") - mu) / sd).clip(-5.0, 5.0), style]).astype("float32")


def eval_nodes(net, features, prev, nxt, chunk=8192):
    a = torch.from_numpy(features)
    out = []
    with torch.inference_mode():
        for start in range(0, len(a), chunk):
            idx = np.arange(start, min(start + chunk, len(a)))
            rows = np.stack([prev[idx], idx, nxt[idx]], 1)
            out.append(net(a[rows]).numpy())
    return np.concatenate(out)


def from_arrays(folder, net, chart, face, f, b, prev, nxt):
    x = normalize(f, face, chart["mu"], chart["sd"])
    linear = b @ chart["reg"][face]
    residual = eval_nodes(net, x, prev, nxt)
    return linear.reshape(-1, 3, 2), (linear + residual * SCALE).reshape(-1, 3, 2)


def load_outline(folder):
    cfg = json.loads((folder / "config.json").read_text())
    net = load_weights(NodeNet(cfg["d"]), folder / "model.safetensors", "cpu")
    with np.load(folder / "stats.npz") as a:
        table = {k: a[k] for k in a}
    return net, table


def predict(model, face, p, on, ends):
    # The only geometry supplied to the network. No coded character id or gvar deltas.
    features, base, prev, nxt = point_features(p, on, ends)
    net, stats = model
    return from_arrays(None, net, stats, face, features, base, prev, nxt)


def instance(p, shifts, weight):
    if not 200 <= weight <= 900:
        raise ValueError("太さは200から900まで指定できます")
    if weight <= 400:
        delta = shifts[:, 0] * (400 - weight) / 200
    elif weight <= 700:
        delta = shifts[:, 1] * (weight - 400) / 300
    else:
        t = (weight - 700) / 200
        delta = shifts[:, 1] * (1 - t) + shifts[:, 2] * t
    return p + delta
