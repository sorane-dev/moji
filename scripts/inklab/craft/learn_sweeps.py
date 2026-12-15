"""Estimate the pressure, two tangents, ordered corner positions
and endpoint offset of a vertical hook or a diagonal at a given depth.
Anonymous skeleton in, parameters relative to the sheet of one hand out.
"""

import json
from argparse import ArgumentParser
from time import monotonic

import numpy as np
import torch
from safetensors.torch import load_file
from torch import nn
from torch.nn import functional as F

import cool
from blocks import save_weights, seed_all
from sources import ROOT, hash_of

root = ROOT / "nibs/craft/quills"
hold = (9, 10)
floor = np.array([4, 0.045, 0.021, 2, 7, 2, 7, 1, 4, 9, 8])
unit = np.array([66, 0.29, 0.07, 63, 81, 56, 81, 45, 65, 35, 40])


def read(k):
    path = root / (k + ".samples")
    assert hash_of(path) == json.loads((root / (k + ".json")).read_text())["sha"]
    return np.fromfile(path, "<f4").reshape(-1, 129)


def plates():
    book = json.loads((root / "book.json").read_text())
    fonts = json.loads((root.parent / "plan.json").read_text())["fonts"]
    return {
        (j, k): (np.array(s["list"]), s["n"])
        for j, (name, *_) in enumerate(fonts)
        for k, s in enumerate(book[name])
        if s
    }


def style(s, n):
    h = s[:, 44:55]
    m = h.mean(0)
    sd = np.maximum(floor, h.std(0))
    cues = np.r_[n - 2, m / unit - 0.5, sd / unit]
    return cues, m, sd


def feature(q, s, n):
    card, m, scale = style(s, n)
    x = np.c_[
        q[:, :43], q[:, 43] / 62 - 2.5, np.broadcast_to(card, (len(q), len(card)))
    ]
    y = (q[:, 44:55] - m) / scale
    return x, y, m, scale


def table(b, raw):
    out = []
    for (j, k), (s, n) in b.items():
        a = raw[(raw[:, 0] == j) & (raw[:, 4] == k)]
        if not len(a):
            continue
        x, y, _m, _sd = feature(a[:, 6:], s, n)
        out.append(np.c_[a[:, :6], x, y])
    return np.concatenate(out).astype(np.float32)


class Nib(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(67, 96),
            nn.SiLU(),
            nn.Linear(96, 96),
            nn.SiLU(),
            nn.Linear(96, 72),
            nn.SiLU(),
            nn.Linear(72, 11),
        )

    def forward(self, x):
        return torch.tanh(self.net(x) / 3.35) * 3.35


@torch.no_grad()
def predict(net, x, device):
    net.eval()
    y = []
    for a in np.array_split(x, len(x) // 3060 + 1):
        y.append(
            net(torch.as_tensor(a, dtype=torch.float32, device=device)).cpu().numpy()
        )
        cool.pace(device)
    return np.concatenate(y).astype(np.float64)


def summaries(a, v):
    return np.stack([v[a[:, 4] == k].mean(0, dtype=np.float64) for k in [1, 2, 3]])


def evaluate(net, b, what, o):
    a = read(what)
    part = table(b, a)
    p = predict(net, part[:, 6:73], o.device)
    err = []
    adj = []
    vals = []
    for (j, k), (s, n) in b.items():
        ids = (part[:, 0] == j) & (part[:, 4] == k)
        if not ids.sum():
            continue
        x = part[ids, 6:73]
        target = part[ids, 73:]
        q, y, _m, sd = feature(s, s, n)
        residual = y - predict(net, q, o.device)
        bias = []
        for d in [1, 7, 36]:
            u = np.c_[np.ones(len(s)), q[:, :44]]
            r = np.linalg.solve(
                u.T @ u + np.diag([0.26] + [1] * 44) * d, u.T @ residual
            )
            bias.append(np.c_[np.ones(len(x)), x[:, :44]] @ r)
        methods = [np.zeros_like(target), p[ids], *(p[ids] + z for z in bias)]
        errors = np.abs(np.stack(methods, 1) - target[:, None, :])
        err.append(errors * sd)
        adj.append(errors)
        vals.append(part[ids, :6])
    a = np.concatenate(vals)
    z = np.concatenate(err)
    r = np.concatenate(adj)
    print(what, len(a), np.bincount(a[:, 4].astype(int)), flush=True)
    for k, item in enumerate(summaries(a, z)):
        print(k + 1, item.round(2))
    print("relative mean", summaries(a, r).mean(0).round(3))


def run(o):
    seed_all(o.seed)
    out = root / o.id
    out.mkdir(exist_ok=True)
    b = plates()
    net = Nib().to(o.device)
    if o.test:
        net.load_state_dict(load_file(out / "model.safetensors"))
        for test in ["validation", "test"]:
            evaluate(net, b, test, o)
        layers = [
            [t.weight.detach().cpu().tolist(), t.bias.detach().cpu().tolist()]
            for t in net.net
            if isinstance(t, nn.Linear)
        ]
        (out / "layers.json").write_text(
            json.dumps(layers, allow_nan=False, separators=(",", ":"))
        )
        return
    tr = read("train")
    a = table(b, tr[~np.isin(tr[:, 0], hold)])
    data = torch.as_tensor(a, device=o.device)
    val = table(b, read("validation"))
    print(
        len(a),
        np.bincount(a[:, 4].astype(int)),
        len(val),
        sum(t.numel() for t in net.parameters()),
        flush=True,
    )
    pcg = np.random.default_rng(o.seed)
    opt = torch.optim.AdamW(net.parameters(), lr=0.00235, weight_decay=0.017)
    sch = torch.optim.lr_scheduler.CosineAnnealingLR(
        opt, T_max=o.steps, eta_min=0.00012
    )
    roles = [np.flatnonzero(a[:, 4] == k) for k in range(1, 4)]
    best = np.inf
    w = np.array(
        [0.16, 0.075, 0.065, 0.042, 0.135, 0.042, 0.135, 0.035, 0.071, 0.12, 0.12]
    )
    g = torch.as_tensor(w, dtype=torch.float32, device=o.device)
    log = {
        "seed": o.seed,
        "steps": o.steps,
        "batch": o.batch,
        "every": o.every,
        "hold": hold,
        "weights": w.tolist(),
        "book": hash_of(root / "book.json"),
        "files": [hash_of(root / (k + ".samples")) for k in ["train", "validation"]],
        "trace": [],
    }
    start = monotonic()
    for step in range(1, o.steps + 1):
        pick = np.concatenate([pcg.choice(r, o.batch // 3) for r in roles])
        batch = data[torch.as_tensor(pick, device=o.device)]
        net.train()
        opt.zero_grad(set_to_none=True)
        y = net(batch[:, 6:73])
        loss = (
            (F.smooth_l1_loss(y, batch[:, 73:], beta=0.32, reduction="none") * g)
            .sum(1)
            .mean()
        )
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0, error_if_nonfinite=True)
        opt.step()
        sch.step()
        cool.pace(o.device)
        if step % o.every and step != o.steps:
            continue
        guess = predict(net, val[:, 6:73], o.device)
        errors = np.abs(guess - val[:, 73:])
        group = np.isin(val[:, 0], hold)
        z = np.array([summaries(val[idx], errors[idx]) for idx in [~group, group]])
        score = float((z[0] * 0.65 + z[1] * 0.35).mean(0) @ w)
        if score < best:
            best = score
            log["step"] = step
            save_weights(net, out)
        print(
            step,
            round(monotonic() - start),
            round(score, 4),
            np.round(z[0] @ w, 4),
            np.round(z[1] @ w, 4),
            log["step"],
            flush=True,
        )
        log["sha"] = hash_of(out / "model.safetensors")
        log["trace"].append(
            {
                "step": step,
                "score": score,
                "by_group": z.tolist(),
                "loss": loss.detach().item(),
            }
        )
        (out / "log.json").write_text(json.dumps(log, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--seed", type=int, default=91454)
    p.add_argument("--steps", type=int, default=6300)
    p.add_argument("--every", type=int, default=300)
    p.add_argument("--batch", type=int, default=1152)
    p.add_argument("--id", default="grip")
    p.add_argument("--device", default="cuda")
    p.add_argument("--test", action="store_true")
    run(p.parse_args())
