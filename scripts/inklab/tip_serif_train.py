"""Fit relative serif size on entirely printed, cross-typeface pairs."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from blocks import seed_all, save_weights
from cool import pace
from sources import ROOT, hash_of
from tip_serif import Case, Panels, Rise, rise
from tip_parallel import data, reference_shapes, trial, to_torch
from tip_matrix import Matrix


def source_pairs(h):
    z = trial(h, "parallel")
    return z[h["tags"][z[:, 1], 4] == 0]


def truth(root, h):
    return rise(reference_shapes(root, h), h["features"][:, 3])


class Validation:
    def __init__(self, root, m, scope, device):
        h = data(root, scope)
        z = source_pairs(h)
        idx = np.random.default_rng(877).permutation(len(z))[:8192]
        pair = z[idx]
        self.draw = Case(h, device)
        self.panel = to_torch(Panels(h, m).sample(), device)
        self.target = to_torch(truth(root, h)[pair[:, 1]], device)
        self.pairs = to_torch(pair, device)

    @torch.inference_mode()
    def evaluate(self, net):
        net.eval()
        pred = []
        for p in self.pairs.split(768):
            pred.append(net(*self.draw.assemble(p, self.panel)))
            pace(self.draw.device)
        out = torch.cat(pred).clamp_min(0)
        return (out - self.target).abs().mean().item()


def run(o):
    seed_all(o.seed)
    rng = np.random.default_rng(o.seed)
    base = o.root / "nibs"
    dest = base / o.out
    dest.mkdir(exist_ok=True, parents=True)
    m = Matrix(o.root)
    args = dict(group=not o.single)
    net = Rise(**args).to(o.device)
    dev = [Validation(o.root, m, scope, o.device) for scope in ["dev", "valid"]]
    h = data(o.root, "train")
    case = Case(h, o.device)
    tab = Panels(h, m)
    z = source_pairs(h)
    examples = to_torch(z, o.device)
    y = to_torch(truth(o.root, h), o.device)
    options = vars(o).copy()
    del options["root"]
    cfg = dict(
        options=options,
        network=args,
        training=hash_of(base / "exchange" / "train.npz"),
        basis=m.stamp,
        pairs=len(z),
    )
    print("rows", len(z), "siblings", case.sibs.shape)
    opt = torch.optim.AdamW(net.parameters(), lr=o.lr, weight_decay=0.025)
    profile = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=o.lr, total_steps=o.steps, pct_start=0.12
    )
    best = 1e6
    logs = []
    t = monotonic()
    for i in range(o.steps + 1):
        if i:
            net.train()
            if i % 12 == 1:
                panels = to_torch(tab.sample(rng), o.device)
            p = examples[rng.integers(len(z), size=o.batch)]
            x, group, hand = case.assemble(p, panels)
            prediction = net(x, group, hand)
            e = prediction - y[p[:, 1]]
            loss = ((e * e + 0.30).sqrt() / (hand[:, 1] + 3).sqrt()).mean()
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 3.0)
            opt.step()
            profile.step()
            pace(o.device)
        if i % o.every == 0 or i == o.steps:
            vals = [z.evaluate(net) for z in dev]
            risk = vals[0] + 0.35 * vals[1]
            logs.append([i, *vals, risk])
            print(i, *(round(x, 4) for x in [*vals, risk]), round(monotonic() - t, 1), flush=True)
            if risk < best:
                save_weights(net, dest)
                cfg["selected"] = i
                best = risk
            (dest / "config.json").write_text(
                json.dumps(dict(**cfg, history=logs), indent=1) + "\n"
            )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--seed", type=int, default=82901)
    p.add_argument("--batch", type=int, default=512)
    p.add_argument("--steps", type=int, default=4200)
    p.add_argument("--every", type=int, default=300)
    p.add_argument("--out", default="serif")
    p.add_argument("--single", action="store_true")
    p.add_argument("--lr", type=float, default=0.00085)
    run(p.parse_args())
