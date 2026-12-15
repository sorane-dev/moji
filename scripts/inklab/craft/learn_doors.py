"""Which walls end flush, how far do they extend, and where is the rail?"""

import json
from argparse import ArgumentParser
from time import monotonic

import numpy as np
import torch
import torch.nn.functional as F
from safetensors.torch import load_file
from torch import nn

import cool
from blocks import save_weights, seed_all
from sources import ROOT, hash_of

base = ROOT / "nibs/craft/doors"


class Foot(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(39, 48), nn.SiLU(), nn.Linear(48, 48), nn.SiLU(), nn.Linear(48, 3)
        )

    def forward(self, x):
        y = self.net(x)
        score = y[:, 0]
        mean = torch.where(x[:, 0] > 0.5, x[:, 34], x[:, 29]) * 60
        length = mean + 68 * y[:, 1].tanh()
        position = 54 * y[:, 2].tanh()
        p = score.sigmoid()
        return (
            torch.where(p > 0.5, length.clamp(5, 128), 0.0),
            position,
            score,
            length,
            p,
        )


def sample(a):
    return torch.where(a[:, 0] > 0.5, a[:, 34], a[:, 29]) * 60


def trainloss(model, b):
    x = b[:, 3:42]
    ext, pos = b[:, 42], b[:, 43]
    _, d, s, v, p = model(x)
    active = (ext > 2).float()
    e = F.smooth_l1_loss(ext, v, reduction="none", beta=4) * active
    a = 18 * F.binary_cross_entropy_with_logits(s, active, reduction="none")
    y = F.smooth_l1_loss(d, pos, reduction="none", beta=10)
    w = (1 + 13 * b[:, 23]) / (1 + (b[:, 44] / 83) ** 2)
    return ((a + e * 0.9 + (p * v - ext).abs() * 0.22 + y * 0.62) * w).mean()


@torch.inference_mode()
def predict(model, b, o, prior=False):
    model.eval()
    chunks = []
    for r in b.split(2048):
        x = r[:, 3:42]
        e, p, s, v, _ = model(x)
        if o.test:
            # The export uses the stricter threshold selected on the validation split.
            e = torch.where(s > 1.0, v.clamp(5, 128), 0.0)
        if prior:
            e = sample(x)
            p = p * 0
        chunks.append(torch.stack([e, p], -1))
        cool.pace(o.device)
    return torch.cat(chunks).cpu().numpy()


def measure(y, r):
    m = np.abs(y - r)
    return np.array(
        [
            *m.mean(0),
            np.mean((y[:, 0] > 2) != (r[:, 0] > 2)),
            np.mean(abs((y - r).sum(1))),
        ]
    )


def scores(model, key, o, show=False, prior=False):
    b = np.fromfile(base / (key + ".samples"), "<f4").reshape(-1, 46)
    y = predict(model, torch.as_tensor(b, device=o.device), o, prior)
    values = []
    for j in np.unique(b[:, 0]):
        ids = b[:, 0] == j
        v = measure(y[ids], b[ids, 42:44])
        values.append(v)
        if show:
            print(
                key,
                int(j),
                ids.sum(),
                v.round(3),
                np.round(y[ids].mean(0), 2),
                np.round(b[ids, 42:44].mean(0), 2),
            )
    if key == "test":
        x = measure(y, b[:, 42:44])
        print("test", len(b), x.round(4))
    return np.stack(values)


def run(o):
    out = base / o.name
    dest = out / "model.safetensors"
    out.mkdir(exist_ok=True)
    seed_all(o.seed)
    model = Foot().to(o.device)
    if o.test:
        model.load_state_dict(load_file(dest))
        for k in ["validation", "test"]:
            scores(model, k, o, True, True)
            scores(model, k, o, True)
        w = [
            [layer.weight.detach().cpu().tolist(), layer.bias.detach().cpu().tolist()]
            for layer in model.net
            if isinstance(layer, nn.Linear)
        ]
        (out / "layers.json").write_text(
            json.dumps(w, allow_nan=False, separators=(",", ":"))
        )
        return
    now = monotonic()
    x = np.fromfile(base / "train.samples", "<f4").reshape(-1, 46)
    print(
        hash_of(base / "train.samples"),
        len(x),
        sum(t.numel() for t in model.parameters()),
    )
    v = scores(model, "validation", o, False, True)
    print("prior", v.round(2))
    log = {
        "steps": o.steps,
        "seed": o.seed,
        "batch": o.batch,
        "count": len(x),
        "train": hash_of(base / "train.samples"),
        "hold": hash_of(base / "validation.samples"),
        "old": v.tolist(),
        "trace": [],
    }
    raw = torch.as_tensor(x, device=o.device)
    rng = np.random.default_rng(o.seed)
    opt = torch.optim.AdamW(model.parameters(), lr=0.0019, weight_decay=0.01)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=0.0028, total_steps=o.steps, pct_start=0.11, cycle_momentum=False
    )
    best = np.inf
    for it in range(1, o.steps + 1):
        model.train()
        idx = torch.as_tensor(rng.integers(len(x), size=o.batch), device=o.device)
        opt.zero_grad(set_to_none=True)
        b = raw[idx].clone()
        b[:, 30:42] += torch.randn_like(b[:, 30:42]) * 0.034
        loss = trainloss(model, b)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        opt.step()
        sched.step()
        cool.pace(o.device)
        if it % o.every and it != o.steps:
            continue
        v = scores(model, "validation", o)
        a = v[:-1].mean(0)
        b = v[-1]
        score = float((a * 0.63 + b * 0.37) @ np.array([1, 0.32, 5, 0.2]))
        if score < best:
            save_weights(model, out)
            log["step"] = it
            best = score
        log["trace"].append(
            {"i": it, "score": score, "v": v.tolist(), "training": loss.detach().item()}
        )
        log["sha"] = hash_of(dest)
        (out / "log.json").write_text(json.dumps(log, allow_nan=False) + "\n")
        print(
            it,
            round(monotonic() - now),
            round(score, 3),
            a.round(2),
            b.round(2),
            log["step"],
        )


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--device", default="cuda")
    p.add_argument("--steps", type=int, default=3800)
    p.add_argument("--every", type=int, default=200)
    p.add_argument("--batch", type=int, default=768)
    p.add_argument("--seed", type=int, default=100327)
    p.add_argument("--test", action="store_true")
    p.add_argument("--name", default="balance")
    run(p.parse_args())
