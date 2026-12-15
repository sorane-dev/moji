"""Learn a constraint on whole sets of endings, without a reference shape.

We contrast original and exchanged pairs. Both candidates are real type,
from the same cut and the same kind of stroke. Any preference for one
isolated end cancels algebraically. No correct coordinate is regressed.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json
import numpy as np
import torch
from torch import nn
from blocks import save_weights, load_weights, seed_all
from cool import pace
from sources import ROOT, hash_of
from tip_exchange import load

MODES = ["seam", "place", "outer", "surround", "full"]


def columns(mode):
    if mode == "seam":
        return [0, 1, 2, 3] + list(range(6, 14))
    if mode == "place":
        return list(range(16))
    if mode in ("outer", "surround"):
        # Frame of the removed terminal. Exclude even partly visible
        # pixels within an em/10 neighbourhood of the seam centre.
        r, c = np.mgrid[:16, :16]
        x = 85 + (c - 7.5) * 550 / 16
        y = (r - 7.5) * 550 / 16
        far = np.hypot(x, y) > 100 + np.sqrt(2) * 550 / 32
        return list(range(4 if mode == "outer" else 16)) + (16 + np.flatnonzero(far)).tolist()
    assert mode == "full"
    return list(range(464))


def branch(n, width, depth):
    layers = [nn.Linear(n, width), nn.SiLU()]
    for _ in range(depth - 1):
        layers.extend([nn.Linear(width, width), nn.SiLU()])
    layers.append(nn.Linear(width, 64, bias=False))
    return nn.Sequential(*layers)


class Binding(nn.Module):
    def __init__(self, mode, width=128, depth=3):
        super().__init__()
        self.mode = mode
        self.register_buffer("cols", torch.tensor(columns(mode)))
        self.room = branch(len(self.cols), width, depth)
        self.arc = branch(44, width, depth)

    def forward(self, x, y):
        return self.room(x.index_select(1, self.cols)), self.arc(torch.cat([x[:, :4], y], 1))

    def match(self, x, y):
        u, v = self(x, y)
        du = u[::2] - u[1::2]
        dv = v[::2] - v[1::2]
        return (du * dv).sum(1)


def agreement(score, epsilon=1e-6):
    a = score > epsilon
    b = score < -epsilon
    tied = (~(a | b)).sum()
    return dict(
        n=len(score),
        wins=int(a.sum()),
        ties=int(tied),
        rate=round(float((a.sum() + 0.5 * tied) / max(1, len(score))), 7),
    )


def summary(data, score):
    i, j, exact = data["pairs"].T
    assert np.isfinite(score).all() and score.shape == i.shape
    k = data["tags"][i, 4]
    by = [agreement(score[k == t]) for t in range(4)]
    mask = exact.astype(bool)
    return dict(
        all=agreement(score),
        exact=agreement(score[mask]),
        roles=by,
        exactRoles=[agreement(score[mask & (k == t)]) for t in range(4)],
        macro=round(float(np.mean([e["rate"] for e in by])), 7),
    )


def tensors(data, device):
    return [torch.as_tensor(data[key], device=device) for key in ("x", "y", "pairs")]


@torch.no_grad()
def scores(net, batch):
    net.eval()
    x, y, index = batch
    a = []
    for j in range(0, len(index), 2048):
        ids = index[j : j + 2048, :2].reshape(-1).long()
        a.append(net.match(x[ids], y[ids]))
        pace(x.device)
    return torch.cat(a).cpu().numpy()


def fit(a, mode, training, train, val, dev):
    seed_all(a.seed)
    base = a.root / "nibs" / "exchange"
    folder = base / mode
    folder.mkdir(exist_ok=True)
    x, y, pairs = train
    net = Binding(mode, a.width, a.depth).to(a.device)
    print(mode, len(net.cols), sum(p.numel() for p in net.parameters()), flush=True)
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=0.075)
    anneal = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=a.lr, total_steps=a.steps, pct_start=0.075, div_factor=9, final_div_factor=12
    )
    start = monotonic()
    kind = training["tags"][training["pairs"][:, 0], 4]
    ix = list(map(lambda k: torch.as_tensor(np.flatnonzero(kind == k), device=a.device), range(4)))
    print([len(z) for z in ix], flush=True)
    ref = {s: hash_of(base / (s + ".npz")) for s in ["train", "dev", "valid"]}
    best = -1
    for step in range(1, a.steps + 1):
        net.train()
        chosen = torch.cat([g[torch.randint(len(g), (a.batch // 4,), device=a.device)] for g in ix])
        ids = pairs[chosen, :2].reshape(-1).long()
        inp = x[ids]
        target = y[ids]
        # The same input dropout pattern is used within each pair so
        # missing pixels cannot provide an accidental correspondence.
        if step % 4:
            mask = nn.functional.dropout(torch.ones_like(inp[::2, 16:]), p=0.09, training=True)
            inp[:, 16:] *= mask.repeat_interleave(2, 0)
            target += torch.randn_like(target) * 0.011
        z = net.match(inp, target)
        loss = (nn.functional.softplus(-z) + 0.003 * z.square()).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(net.parameters(), 2.0)
        opt.step()
        anneal.step()
        pace(a.device)
        if step % a.every == 0 or step == a.steps:
            result = [summary(d, scores(net, t)) for d, t in (dev, val)]
            transfer, known = result
            rate = transfer["macro"] + 0.22 * known["macro"] + 0.10 * known["exact"]["rate"]
            print(
                step,
                round(loss.item(), 3),
                *[(r["macro"], r["exact"]["rate"]) for r in result],
                round(rate, 5),
                round(monotonic() - start, 1),
                flush=True,
            )
            if rate > best:
                best = rate
                save_weights(net, folder)
                info = dict(
                    mode=mode,
                    depth=a.depth,
                    width=a.width,
                    seed=a.seed,
                    lr=a.lr,
                    batch=a.batch,
                    steps=a.steps,
                    epoch=step,
                    quality=rate,
                    dev=transfer,
                    known=known,
                    inputs=ref,
                    model=hash_of(folder / "model.safetensors"),
                )
                (folder / "config.json").write_text(json.dumps(info, indent=1) + "\n")


def restore(root, mode, device="cpu"):
    p = root / "nibs" / "exchange" / mode
    cfg = json.loads((p / "config.json").read_text())
    assert cfg["model"] == hash_of(p / "model.safetensors")
    net = Binding(cfg["mode"], cfg["width"], cfg["depth"])
    return load_weights(net, p / "model.safetensors", device), cfg


def run(a):
    training = load(a.root, "train")
    v = load(a.root, "valid")
    d = load(a.root, "dev")
    assert not np.isin(training["tags"][:, 2], v["tags"][v["pairs"][:, :2].ravel(), 2]).any()
    train = tensors(training, a.device)
    val = (v, tensors(v, a.device))
    dev = (d, tensors(d, a.device))
    for mode in a.modes:
        fit(a, mode, training, train, val, dev)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--steps", type=int, default=6500)
    p.add_argument("--every", type=int, default=500)
    p.add_argument("--batch", type=int, default=768)
    p.add_argument("--width", type=int, default=128)
    p.add_argument("--depth", type=int, default=3)
    p.add_argument("--seed", type=int, default=18241)
    p.add_argument("--lr", type=float, default=0.002)
    p.add_argument("--modes", choices=MODES, nargs="+", default=MODES)
    run(p.parse_args())
