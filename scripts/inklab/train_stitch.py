"""Score and learn seam types given the observed plan.

The numbers in this file measure predictability under teacher forcing.
Generation takes only a predicted plan, labels and a seed.
"""

import argparse
import copy
import json
import math
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from torch.nn import functional as F

from blocks import ema_update, seed_all, save_weights
from column_bank import load
from column_stitches import TAPER
from metrics import interval
from sources import ROOT, hash_of
from stitch_net import Motif


class Partition:
    def __init__(self, root, split, charts):
        p = root / "column-stitches"
        d = load(root, split)
        with np.load(p / (split + ".npz")) as z:
            ids = z["where"]
            self.obs = z["patches"].astype(np.float32) / 255.0
            self.target = torch.tensor(z["ids"], dtype=torch.long)
            self.link = z["cross"]
        self.ids = ids
        pair = ids[:, None] + np.arange(2)
        self.y = torch.tensor(d["y"][pair], dtype=torch.long)
        self.settings = torch.tensor(d["tags"][pair], dtype=torch.long)
        assert np.array_equal(self.settings[:, 0, 0], self.link)
        self.form = torch.tensor(charts[d["y"][pair], d["tags"][pair, 1]])
        self.page = d["id"][ids, 0]
        self.novel = d["novel"][ids].astype(bool)

    def call(self, index, net):
        return net(self.y[index], self.settings[index], self.form[index])


@torch.inference_mode()
def validation(p, net):
    return torch.cat([p.call(sl, net) for sl in torch.arange(len(p.ids)).split(512)])


def describe(p, net, centers, prior):
    logits = validation(p, net)
    prob = logits.softmax(-1).numpy()
    x = np.arange(len(p.ids))
    y = p.target.numpy()
    gain = np.log2(np.maximum(1.0e-10, prob[x, y]) / prior[p.link, y])
    before = np.concatenate([p.form[:, 0, -4:].numpy(), p.form[:, 1, :4].numpy()], axis=1)
    estimate = np.einsum("bk,bkij->bij", prob, centers[p.link])
    after = before + TAPER * (estimate - before)

    def mse(data):
        return np.square(data - p.obs).mean((1, 2))

    error = mse(after)
    original = mse(before)

    def group(mask):
        out = {}
        pages, i = np.unique(p.page[mask], return_inverse=True)
        for k, value in dict(
            bits_gain=gain,
            old_mse=original,
            mse=error,
            change=error - original,
            accuracy=(prob.argmax(1) == y) * 1.0,
        ).items():
            by_page = np.bincount(i, weights=value[mask]) / np.bincount(i)
            out[k] = dict(
                mean=float(value[mask].mean()), by_page=float(by_page.mean()), ci=interval(by_page)
            )
        return dict(n=int(mask.sum()), pages=len(pages), **out)

    return {
        label: group(mask)
        for label, mask in [
            ("all", p.link >= 0),
            ("crossing", p.link > 0),
            ("apart", p.link == 0),
            ("novel", p.novel),
        ]
    }


def run(root, steps, batch, seed):
    seed_all(seed)
    folder = root / "column-stitches"
    origin = hash_of(folder / "config.json")
    with np.load(folder / "vocab.npz") as z:
        centers = z["centers"]
        counts = z["counts"]
    prior = (counts + 1.0) / (counts + 1.0).sum(1, keepdims=True)
    with np.load(root / "column-bank/bank.npz") as z:
        charts = z["avg"]
    train = Partition(root, "train", charts)
    val = Partition(root, "val", charts)
    net = Motif(len(charts))
    ema = copy.deepcopy(net).requires_grad_(False).eval()
    optimizer = torch.optim.AdamW(net.parameters(), lr=0.0015, betas=(0.9, 0.982))
    best = 1.0e9
    t = monotonic()
    for step in range(1, steps + 1):
        ids = torch.randint(len(train.ids), (batch,))
        logits = train.call(ids, net)
        loss = F.cross_entropy(logits, train.target[ids], label_smoothing=0.012)
        eta = (
            0.00185
            * min(1.0, step / 200)
            * (0.09 + 0.91 * math.cos(step / steps * math.pi / 2) ** 2)
        )
        for g in optimizer.param_groups:
            g["lr"] = eta
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.5)
        optimizer.step()
        ema_update(ema, net, min(0.994, step / (step + 1)))
        if step in (1, steps) or step % 360 == 0:
            metric = float(F.cross_entropy(validation(val, ema), val.target))
            print(
                step,
                round(float(loss.detach()), 5),
                round(metric, 6),
                round(monotonic() - t, 1),
                flush=True,
            )
            if metric < best:
                best = metric
                selected = step
                model = copy.deepcopy(ema)
    save_weights(model, folder)
    cfg = dict(
        source=origin,
        vocab=len(charts),
        steps=steps,
        batch=batch,
        seed=seed,
        selected=selected,
        loss=best,
    )
    (folder / "model.json").write_text(json.dumps(cfg, indent=1) + "\n")
    reports = {}
    for k, p in [("val", val), ("test", Partition(root, "test", charts))]:
        report = describe(p, model, centers, prior)
        reports[k] = report
        print(k, report["novel"], flush=True)
    (folder / "teacher.json").write_text(json.dumps(reports, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--steps", type=int, default=8640)
    p.add_argument("--batch", type=int, default=384)
    p.add_argument("--seed", type=int, default=828446)
    run(**vars(p.parse_args()))
