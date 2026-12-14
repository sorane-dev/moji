"""Learn contextual spelling adjustments on whole training books.
Compare the default prior and the book prior on the validation books only.
"""

import argparse
import copy
import json
import math
from pathlib import Path
from time import monotonic

import numpy as np
from scipy.special import softmax
import torch
from torch.nn import functional as F

from blocks import seed_all, save_weights, ema_update
from jibo_data import read
from spelling_count import Inventory, book_average, entropy, prob, within_book, safe
from spelling_data import load
from spelling_net import Head, Features, predict
from sources import ROOT, hash_of


def form_prior(a, bank, d, strength):
    # Exclude the current variant from both pooled and book counts.
    label = a.label[d["v"]]
    local = a.local[d["v"]]
    eye = np.eye(a.width, dtype=np.int32)[local]
    fallback = prob(bank["hist"][label] - eye, a.mask[label], 0.5)
    k = d["b"] * a.size + label
    hist = np.zeros((int(k.max()) + 1, a.width), np.int32)
    np.add.at(hist, (k, local), 1)
    personal = prob(hist[k] - eye, fallback, strength)
    return fallback, personal


class Validation:
    def __init__(self, root, a, bank, features, strength):
        d = load(root, "val")
        truth = a.encode(d)
        mask = d["multi"] & ~d["reference"]
        self.x = features.arrays(d["text"][mask])
        self.labels = truth["label"][mask]
        self.y = truth["y"][mask]
        self.b = d["b"][mask]
        fallback, hist = within_book(a, bank, d)
        self.p0 = fallback[mask]
        self.p1 = prob(hist[mask], self.p0, strength)

    def __call__(self, net):
        z = predict(net, self.x, self.labels)
        rows = []
        for p in [self.p0, self.p1]:
            prob = softmax(safe(p) + z, 1)
            bits = entropy(prob, self.y)
            hit = prob.argmax(1) == self.y
            rows.append([round(book_average(bits, self.b), 7), round(book_average(hit, self.b), 7)])
        return float(np.mean([s[0] for s in rows])), rows


def train(root, out, steps, batch, dim, lr, seed, check, prior):
    seed_all(seed)
    path = out or root / "spelling-model"
    path.mkdir(exist_ok=True, parents=True)
    folder = root / "spelling"
    d = load(root, "train")
    coef = read(folder / "weights.json")
    strength = coef["scale"]
    assert hash_of(folder / "counts.npz") == coef["bank"]
    with np.load(folder / "counts.npz") as z:
        bank = dict(z)
    a = Inventory(root)
    truth = a.encode(d)
    basic, personal = form_prior(a, bank, d, strength)
    x0 = torch.tensor(safe(basic), dtype=torch.float32)
    x1 = torch.tensor(safe(personal), dtype=torch.float32)
    lex = Features.training(d["text"])
    x = torch.from_numpy(lex.arrays(d["text"]))
    y = torch.from_numpy(truth["y"])
    labels = torch.from_numpy(truth["label"])
    net = Head(a, len(lex.keys), dim)
    opt = torch.optim.AdamW(
        net.parameters(), lr=lr, betas=(0.9, 0.96), weight_decay=0.03, foreach=True
    )
    rng = np.random.default_rng(seed)
    # Keep throughput and breadth when mixing short and long books.
    group = d["b"]
    k = np.bincount(group)[group]
    w = d["multi"] * k**-0.43
    indices = torch.from_numpy(rng.choice(len(k), size=(steps, batch), p=w / w.sum()))
    val = Validation(root, a, bank, lex, strength)
    cfg = dict(
        dim=dim,
        steps=steps,
        batch=batch,
        lr=lr,
        seed=seed,
        prior=prior,
        check=check,
        strength=strength,
        table=coef["bank"],
        examples=len(group),
        train=read(folder / "config.json")["splits"]["train"]["hash"],
        parameters=sum(t.numel() for t in net.parameters()),
        tokens=lex.keys.tolist(),
        choices=a.choices.tolist(),
    )
    best = float("inf")
    ema = copy.deepcopy(net).requires_grad_(False).eval()
    logs = []
    print(
        "words",
        len(lex.keys),
        "dim",
        dim,
        "examples",
        len(group),
        "parameters",
        cfg["parameters"],
        flush=True,
    )
    t0 = monotonic()
    for i in range(1, steps + 1):
        ix = indices[i - 1]
        p = (
            x0[ix]
            if prior == "global"
            else x1[ix]
            if prior == "book"
            else torch.where(torch.rand(batch, 1) < 0.18, x0[ix], x1[ix])
        )
        z = net(x[ix], labels[ix])
        loss = F.cross_entropy(p + z, y[ix])
        for group in opt.param_groups:
            group["lr"] = (
                lr * min(1, i / 260.0) * (0.07 + 0.93 * math.cos(0.5 * math.pi * i / steps) ** 2)
            )
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.5)
        opt.step()
        ema_update(ema, net, min(0.993, 1.0 - 10.0 / (10.0 + i)))
        if i % check == 0 or i == steps:
            score, rows = val(ema)
            print(
                i,
                round(float(loss.detach()), 6),
                round(score, 6),
                rows,
                round(monotonic() - t0, 2),
                flush=True,
            )
            logs.append(dict(step=i, score=score, rows=rows))
            if score < best:
                best = score
                save_weights(ema, path)
                (path / "config.json").write_text(
                    json.dumps(cfg | dict(selected=i, criterion=score), indent=1) + "\n"
                )
            (path / "history.json").write_text(json.dumps(logs, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--steps", type=int, default=7600)
    p.add_argument("--check", type=int, default=200)
    p.add_argument("--batch", type=int, default=288)
    p.add_argument("--lr", type=float, default=0.0024)
    p.add_argument("--dim", type=int, default=48)
    p.add_argument("--seed", type=int, default=496124)
    p.add_argument("--prior", choices=["global", "book", "mixed"], default="book")
    train(**vars(p.parse_args()))
