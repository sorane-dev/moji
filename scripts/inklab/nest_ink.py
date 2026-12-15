"""Joint training of placement and anisotropic contour adjustment."""

from time import monotonic
from pathlib import Path
import json

import torch
from torch import nn
import numpy as np

from blocks import load_weights, save_weights, seed_all
from cool import pace
from nest_basis import WIDTH, collect
from nest_batches import Batches
from nest_flux import raster
from nest_model import Layout, restore, geometry, apply, match, feed, objective
from nest_train import reduce, validate, parser
from sources import hash_of


class Reflow(nn.Module):
    def __init__(self, arch, rank=WIDTH):
        super().__init__()
        self.layout = Layout(**arch)
        self.rank = rank
        if rank:
            d = arch["d"]
            self.adjust = feed(d + 9, d, 2 * rank)
            nn.init.normal_(self.adjust[-1].weight, std=0.003)
            nn.init.zeros_(self.adjust[-1].bias)

    def forward(self, z, atlas):
        h, r = self.layout(z)
        b = geometry(z["base"], r)
        raw = apply(z, b)
        if not self.rank:
            return raw, r, r.new_zeros(())
        coeff = self.adjust(torch.cat([h, r, b], -1))
        div = match(coeff, z["layer"]).reshape(len(raw), raw.shape[1], 2, self.rank)
        phi = atlas[z["point"]].float() * (1 / 60.0)
        move = (div * phi).sum(-1)
        limit = match(b[..., 2:].clamp(0.12, 1.0), z["layer"])
        strength = limit * 0.025 + 0.004
        delta = strength * 2.8 * torch.tanh(move / 2.8)
        # Encourage small local changes of the shared path program.
        mask = (z["flags"] != 0).float()
        dist = (raw[:, 1:] - raw[:, :-1]).detach().square().sum(-1).add(0.014**2)
        step = (delta[:, 1:] - delta[:, :-1]).square().sum(-1)
        pen = (step / dist * mask[:, 1:]).sum() / mask.sum()
        reg = pen * 0.064 + coeff.square().mean() * 0.002
        return raw + delta, r, reg


def atlas_for(b, rank):
    if not rank:
        return None
    return torch.from_numpy(collect(b)[:, :, :rank].copy()).to(b.device)


def recover(path, device="cpu"):
    path = Path(path)
    cfg = json.loads((path / "config.json").read_text())
    model = Reflow(cfg["arch"], cfg["rank"])
    return load_weights(model, path / "model.safetensors", device), cfg


def ink_loss(im, t):
    # Use the signed coverage including overlaps for one of the costs.
    y = im.clamp(0.0, 1.0)
    invalid = (im - y).square().mean()
    mass = (im.mean((1, 2)) - t.mean((1, 2))).abs().mean()

    def robust(q):
        return (q.square() + 0.015**2).sqrt().mean() - 0.015

    diff = y - t
    profiles = sum(robust(diff.mean(d)) for d in (1, 2))
    return (
        robust(diff)
        + 0.68 * robust(reduce(diff, 16))
        + 0.51 * robust(reduce(diff, 8))
        + 0.23 * profiles
        + 0.53 * mass
        + 1.7 * invalid
    )


def train(opts):
    t0 = monotonic()
    seed_all(opts.seed)
    device = opts.device
    path = opts.root / "nest" / opts.out
    path.mkdir(exist_ok=True, parents=True)
    b = Batches(opts.root, device)
    train = b.subset("train")
    val = b.subset("val", True)
    source, cfg = restore(opts.root / "nest" / opts.init)
    assert b.cfg == cfg["inputs"]
    model = Reflow(cfg["arch"], opts.rank)
    model.layout.load_state_dict(source.state_dict())
    model = model.to(device)
    table = atlas_for(b, opts.rank)
    lr = [opts.lr]
    groups = [{"params": model.layout.parameters(), "lr": opts.lr}]
    if opts.rank:
        lr.append(opts.lr * 5)
        groups.append({"params": model.adjust.parameters(), "lr": lr[1]})
    opt = torch.optim.AdamW(groups, weight_decay=0.042)
    batch = opts.batch
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt,
        max_lr=lr,
        epochs=opts.epochs,
        steps_per_epoch=(len(train) + batch - 1) // batch,
        pct_start=0.12,
        div_factor=6.0,
        final_div_factor=15.0,
    )
    rng = np.random.default_rng(opts.seed)
    best = -1.0
    log = []
    meta = {
        "arch": cfg["arch"],
        "rank": opts.rank,
        "inputs": b.cfg,
        "init": hash_of(opts.root / "nest" / opts.init / "model.safetensors"),
        "options": vars(opts).copy(),
    }
    del meta["options"]["root"]
    for epoch in range(1, opts.epochs + 1):
        model.train()
        scores = []
        for i, ids in enumerate(b.sequence(train, batch, rng)):
            z = b.batch(ids, True, True)
            xy, r, reg = model(z, table)
            n = opts.pixels
            im = raster(xy, z["flags"], n, 5)
            loss = ink_loss(im, reduce(z["ink"], n)) + 0.066 * objective(z, r) + reg
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 0.65)
            opt.step()
            sched.step()
            scores.append(loss.detach())
            pace(device)
            if i == 10 and epoch == 1:
                print("first", i, float(loss.detach()), round(monotonic() - t0, 2))
        stats = validate(b, val, model, batch, lambda m, z: m(z, table)[0])
        entry = {"epoch": epoch, "loss": float(torch.stack(scores).mean()), **stats}
        log.append(entry)
        print(
            epoch,
            *(f"{k} {v:.5f}" for k, v in entry.items() if k != "epoch"),
            round(monotonic() - t0, 1),
        )
        if stats["score"] > best:
            best = stats["score"]
            save_weights(model, path)
            (path / "config.json").write_text(json.dumps({**meta, "best": entry}, indent=1) + "\n")
        (path / "log.json").write_text(json.dumps(log, indent=1) + "\n")


if __name__ == "__main__":
    p = parser()
    p.description = __doc__
    p.add_argument("--rank", type=int, choices=(0, 6, 16), default=16)
    p.add_argument("--pixels", type=int, choices=(32, 64, 128), default=64)
    p.add_argument("--init", default="layout")
    p.set_defaults(out="ink", epochs=16, lr=0.00034, batch=320)
    train(p.parse_args())
