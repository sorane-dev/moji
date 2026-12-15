"""Reference-set inference without torch, on normalized open curves."""

from pathlib import Path

import numpy as np
from safetensors.numpy import load_file
from scipy.special import expit, softmax

from cap_data import FOLDER, extract, KANA
from cap_task import whiten
from panel_context import read_json
from sources import hash_of


def norm(t):
    return t / np.sqrt(1.0 + (t * t).mean(-1, keepdims=True))


def examples(letters, images):
    lookup = []
    table = []
    for c, x in zip(letters, images, strict=True):
        if c in KANA:
            u = extract(x, c)
            table.extend(u)
            lookup.extend([c] * len(u))
    return lookup, np.asarray(table).reshape(-1, 104)


class Artist:
    def __init__(self, root, kind, task=None):
        folder = root / FOLDER
        if task is None:
            with np.load(folder / "scale.npz") as z:
                self.center, self.sigma = z["center"], z["scale"]
        else:
            self.center, self.sigma = task.center, task.sigma
        self.kind = kind
        if kind in ("nearest", "equal"):
            self.sha = None
            return
        path = folder / kind
        cfg = read_json(path / "config.json")
        assert cfg["source"] == hash_of(folder / "contacts.json")
        assert cfg["model"] == hash_of(Path(__file__).with_name("cap_net.py"))
        self.heads = cfg["params"]["h"]
        self.w = load_file(path / "model.safetensors")
        self.sha = hash_of(path / "model.safetensors")

    def linear(self, key, x):
        return x @ self.w[key + ".weight"].T + self.w[key + ".bias"]

    def run(self, key, x):
        y = self.linear(key + ".0", x)
        return self.linear(key + ".2", y * expit(y))

    def encode(self, x):
        z = whiten(x, self.center, self.sigma)
        v = self.run("encoder", z)
        return z, self.linear("readout", v * expit(v))

    def predict(self, ask, table, mask=None, mode="soft"):
        if mask is None:
            mask = np.ones((len(ask), len(table)), bool)
        if len(table) == 0:
            return ask[:, 22:], np.ones((len(ask), 1))
        if self.kind in ("nearest", "equal"):
            if self.kind == "equal":
                score = np.zeros(mask.shape)
            else:
                scale = np.array([0.61, 0.61, 0.38, 0.38, 0.6, 0.4, 0.4, 0.64])
                score = -(((ask[:, None, :8] - table[None, :, :8]) / scale) ** 2).sum(-1) * 0.75
            weights = softmax(
                np.column_stack([np.where(mask, score, -1.0e4), np.full(len(ask), -7.0)]), 1
            )
        else:
            x, u = self.encode(ask)
            target, v = self.encode(table)
            h = self.heads
            score = norm(u[:, :h]) @ norm(v[:, h : 2 * h]).T * h**-0.5 + v[:, 2 * h]
            weights = softmax(np.column_stack([np.where(mask, score, -1.0e4), u[:, 2 * h + 1]]), 1)
        w = weights
        if mode == "hard":
            w = np.eye(w.shape[1])[w.argmax(1)]
        elif mode == "temper":
            w = weights**2
            w /= w.sum(1, keepdims=True)
        y = w[:, :-1] @ table[:, 22:] + w[:, -1:] * ask[:, 22:]
        if self.kind == "synth" and mode != "hard":
            q = w[:, :-1] @ target[:, 22:] + w[:, -1:] * x[:, 22:]
            d = self.run(
                "decoder", np.column_stack([norm(u[:, -h:]), w[:, :-1] @ norm(v[:, -h:]), q])
            )
            y[:, 2:-2] += d * self.sigma[24:-2]
        return y, weights
