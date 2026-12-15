"""What is the thickness of each bar, and the clearance between them?

Fit one shared model to weak measurements on independent metal-type-style
prints. It sees no codepoint, source outline, target image or font name.
"""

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
from tip_press_cache import TRAIN

base = ROOT / "nibs/craft/aisles"

HOLD = [6, 8, 17, 19]


def rows(i):
    return np.fromfile(base / f"hand{i:02d}.samples", "<f4").reshape(-1, 54)


def xy(data):
    ax = data[:, 14]
    label = data[:, 49:54]
    q = data[:, 6:14]
    f = data[:, 14:47]
    nominal = np.where(ax > 0.5, (q[:, 2] + 1) * 78.125, (q[:, 3] + 1) * 62.5)
    quality = (data[:, 47] >= 0.27) & (data[:, 48] <= 11)
    width = label[:, 2:4]
    trust = np.clip((data[:, 47] + 0.12) * 1.25, 0, 1) / (
        1 + np.square(data[:, 48] / 10)
    )
    valid = quality & (
        (width > 0.22 * nominal[:, None]) & (width < 1.43 * nominal[:, None] + 12)
    ).all(-1)
    # Compute the ratio relative to the measured, directional weight.
    pitch = np.maximum(35, f[:, 8] * 200)
    traits = np.column_stack(
        (
            nominal / 60 - 1,
            f[:, 1] * nominal / pitch,
            f[:, 1] * np.exp(-pitch / nominal),
            q[:, 6] - q[:, 4],
            q[:, 5] - 0.5 * q[:, 4],
            q[:, 7] * 0.36,
        )
    )
    x = np.column_stack([traits, f, nominal])
    y = np.column_stack([label, valid, trust])
    return x, y


class Width(nn.Module):
    def __init__(self, size=64):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(39, size),
            nn.SiLU(),
            nn.Linear(size, size),
            nn.SiLU(),
            nn.Linear(size, size),
            nn.SiLU(),
            nn.Linear(size, 5),
        )

    def forward(self, x):
        logits = self.net(x[:, :-1])
        offset = 34 * logits[:, :2].tanh()
        w = x[:, -1:] * (1 + 0.75 * logits[:, 2:4].tanh())
        return offset, w, logits[:, 4]


def measures(x, y, model, prior=False):
    s, w, c = model(x)
    if prior:
        s = torch.zeros_like(s)
        w = x[:, -1:].expand(-1, 2)
    pair = x[:, 7]
    gap = x[:, 14] * 200 + s[:, 1] - s[:, 0] - w.mean(-1)
    ink = (w - y[:, 2:4]).abs().mean(-1)
    center = (s - y[:, :2]).abs().mean(-1)
    clear = (y[:, 4] - gap).abs() * pair
    loss = F.binary_cross_entropy_with_logits(c, y[:, 5], reduction="none")
    err = (ink + center * 0.34 + clear * 0.48) * y[:, 5] * y[:, 6] + 3 * loss
    stats = torch.stack([ink, center, clear, loss, pair], 1)
    totals = torch.cat([stats * y[:, 5:6], y[:, 5:6]], 1).detach()
    return err.mean(), totals


def summary(values):
    ink, shift, white, _bce, pair, valid = values
    return np.array([ink, shift, white * valid / max(pair, 1)]) / max(1.0, valid)


@torch.inference_mode()
def verify(model, x, y, batches, device, prior=False):
    model.eval()
    scores = []
    for ids in batches:
        ix = torch.as_tensor(ids, device=device)
        scores.append(measures(x[ix], y[ix], model, prior)[1])
        cool.pace(device)
    return torch.cat(scores).cpu().numpy()


def split(ids, size=4096):
    return np.array_split(ids, 1 + len(ids) // size)


def check(o):
    dest = base / o.name
    model = Width().to(o.device)
    model.load_state_dict(load_file(dest / "model.safetensors"))
    for i in range(21, 25):
        raw = rows(i)
        x, y = [torch.as_tensor(a, device=o.device) for a in xy(raw)]
        groups = split(np.arange(len(raw)))
        a, b = [verify(model, x, y, groups, o.device, v) for v in (True, False)]
        print(
            i,
            len(raw),
            int(b[:, -1].sum()),
            summary(a.sum(0)).round(2),
            summary(b.sum(0)).round(2),
        )
        if i == 23:
            sel = np.where(
                np.isin(raw[:, 1], [ord("聱"), ord("艗")]) & (raw[:, 15] == 1)
            )[0]
            with torch.inference_mode():
                u, w, f = model(x[sel])
                cool.pace(o.device)
                for j, yhat, r, score in zip(
                    sel,
                    u.cpu().numpy(),
                    w.cpu().numpy(),
                    f.sigmoid().cpu().numpy(),
                    strict=True,
                ):
                    pitch = raw[j, 22] * 200
                    print(
                        chr(int(raw[j, 1])),
                        *(int(v) for v in raw[j, 4:6]),
                        np.rint(raw[j, 51:54]),
                        np.rint([*r, pitch + yhat[1] - yhat[0] - r.mean()]),
                        round(float(score), 2),
                    )
    layers = [
        [
            model.net[i].weight.detach().cpu().tolist(),
            model.net[i].bias.detach().cpu().tolist(),
        ]
        for i in [0, 2, 4, 6]
    ]
    (dest / "ink.json").write_text(
        json.dumps(layers, separators=(",", ":"), allow_nan=False)
    )


def run(o):
    if o.check:
        return check(o)
    t = monotonic()
    seed_all(o.seed)
    gen = np.random.default_rng(o.seed)
    dest = base / o.name
    dest.mkdir(exist_ok=True)
    raw = np.concatenate([rows(j) for j in range(len(TRAIN))])
    hold = np.isin(raw[:, 0], HOLD)
    train = np.flatnonzero((~hold) & (raw[:, 2] == 0))
    val = [np.flatnonzero((hold == k) & (raw[:, 2] == 1)) for k in [False, True]]
    x, y = [torch.as_tensor(a, device=o.device) for a in xy(raw)]
    model = Width().to(o.device)
    print(
        "fit",
        len(train),
        int(y[train, 5].sum()),
        "val",
        list(map(len, val)),
        sum(t.numel() for t in model.parameters()),
    )
    plan = [split(a) for a in val]

    def score(prior=False):
        v = [verify(model, x, y, b, o.device, prior).astype(float).sum(0) for b in plan]
        return np.stack([summary(a) for a in v])

    before = score(True)
    print("nominal", before.round(3))
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.0018, weight_decay=0.026)
    rate = torch.optim.lr_scheduler.OneCycleLR(
        optimizer,
        max_lr=0.002,
        total_steps=o.steps,
        pct_start=0.10,
        cycle_momentum=False,
    )
    best = np.inf
    log = {
        "hold": HOLD,
        "seed": o.seed,
        "steps": o.steps,
        "every": o.every,
        "batch": o.batch,
        "count": len(train),
        "likely": int(y[train, 5].sum()),
        "val": list(map(len, val)),
        "previous": before.tolist(),
        "evaluation": [],
        "hashes": [hash_of(base / f"hand{j:02d}.samples") for j in range(len(TRAIN))],
    }
    for it in range(1, o.steps + 1):
        ids = torch.as_tensor(
            train[gen.integers(len(train), size=o.batch)], device=o.device
        )
        model.train()
        optimizer.zero_grad(set_to_none=True)
        x0 = x[ids].clone()
        # Withhold global family clues in a subset. All samples get the
        # nominal weight and the local distribution of adjacent strokes.
        x0[:, 3:6] *= torch.rand((o.batch, 1), device=o.device) > 0.22
        loss, _ = measures(x0, y[ids], model)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        optimizer.step()
        rate.step()
        cool.pace(o.device)
        if it % o.every and it != o.steps:
            continue
        metrics = score()
        value = float(np.array([0.46, 0.54]) @ metrics @ np.array([0.48, 0.15, 0.37]))
        if value < best:
            best = value
            log["selected"] = it
            save_weights(model, dest)
        elapsed = round(monotonic() - t, 2)
        log["evaluation"].append(
            {
                "step": it,
                "time": elapsed,
                "loss": float(loss.detach()),
                "score": value,
                "valid": metrics.tolist(),
            }
        )
        log["sha"] = hash_of(dest / "model.safetensors")
        (dest / "report.json").write_text(
            json.dumps(log, indent=1, allow_nan=False) + "\n"
        )
        print(
            it,
            elapsed,
            round(value, 3),
            metrics.flatten().round(2),
            log["selected"],
            flush=True,
        )


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--device", default="cuda")
    p.add_argument("--name", default="space")
    p.add_argument("--check", action="store_true")
    p.add_argument("--steps", type=int, default=5800)
    p.add_argument("--batch", type=int, default=2048)
    p.add_argument("--every", type=int, default=400)
    p.add_argument("--seed", type=int, default=151098)
    run(p.parse_args())
