"""Predict how one printed hand draws serifs and upturned strokes.

No glyph ID, family ID, or target glyph shape. Relative to an empirical
sheet, the network predicts how far each feature departs from its own mean.
A per-sheet ridge calibration is fitted from the same support letters.
"""

import json
from argparse import ArgumentParser
from dataclasses import dataclass
from time import monotonic

import numpy as np
import torch
import torch.nn.functional as F
from safetensors.torch import load_file
from torch import nn

import cool
from blocks import save_weights, seed_all
from sources import ROOT, hash_of


@dataclass(frozen=True)
class Task:
    width: int
    shape: tuple
    low: tuple
    weights: tuple
    steps: int
    every: int


TASKS = {
    "serifs": Task(
        90,
        (64, 48),
        (0.6, 6, 3, 0.8, 0.017, 0.012, 8, 6),
        (0.14, 0.234, 0.218, 0.071, 0.047, 0.04, 0.14, 0.11),
        4800,
        300,
    ),
    "risers": Task(
        145,
        (48, 32),
        (1, 1, 4, 2, 1, 3, 0.8, 8, 0.8, 8, 6, 6),
        (0.08, 0.1, 0.06, 0.04, 0.025, 0.035, 0.04, 0.14, 0.045, 0.155, 0.14, 0.14),
        2700,
        150,
    ),
}
hold = (9, 10)


def read(scope, o):
    base = o.base
    path = base / (scope + ".samples")
    assert hash_of(path) == json.loads((base / (scope + ".json")).read_text())["sha"]
    return np.fromfile(path, "<f4").reshape(-1, o.task.width)


def cards(base):
    actual = json.loads((base / "book.json").read_text())
    order = json.loads((base.parent / "plan.json").read_text())["fonts"]
    return {
        i: np.array(actual[name]["list"])
        for i, (name, *_) in enumerate(order)
        if name in actual and "list" in actual[name]
    }


def profile(s, o):
    low = np.array(o.task.low)
    y = s[:, 27 : 27 + len(o.task.low)]
    mean = y.mean(0)
    scale = np.maximum(low, y.std(0))
    return mean, scale


def gather(data, books, o):
    out = []
    for i in np.unique(data[:, 0]).astype(int):
        a = data[data[:, 0] == i]
        y = a[:, 31 : 31 + len(o.task.low)]
        m, s = profile(books[i], o)
        z = (y - m) / s
        out.append(np.column_stack([a[:, :4], a[:, 4:31], z]))
    return np.concatenate(out).astype(np.float32)


class Guide(nn.Module):
    def __init__(self, task):
        super().__init__()
        a, b = task.shape
        self.net = nn.Sequential(
            nn.Linear(27, a),
            nn.SiLU(),
            nn.Linear(a, a),
            nn.SiLU(),
            nn.Linear(a, b),
            nn.SiLU(),
            nn.Linear(b, len(task.low)),
        )

    def forward(self, x):
        return 2.85 * torch.tanh(self.net(x) / 2.85)


def basis(x):
    return np.column_stack([np.ones(len(x)), x])


def calibrate(x, y, p, gain=1):
    mat = basis(x)
    return np.linalg.solve(
        mat.T @ mat + np.diag([0.27] + [1] * x.shape[1]) * gain, mat.T @ (y - p)
    )


@torch.inference_mode()
def predict(model, x, o):
    model.eval()
    y = []
    for r in np.array_split(x, len(x) // 2048 + 1):
        y.append(model(torch.as_tensor(r, device=o.device, dtype=torch.float32)))
        cool.pace(o.device)
    return torch.cat(y).cpu().numpy().astype(float)


def validation(model, raw, books, o, variant=False):
    data = gather(raw, books, o)
    estimates = predict(model, data[:, 4:31], o)
    results = []
    for j in np.unique(data[:, 0]).astype(int):
        ids = data[:, 0] == j
        x = data[ids, 4:31].astype(float)
        z = data[ids, 31:].astype(float)
        s = books[j]
        u = s[:, :27]
        m, sigma = profile(s, o)
        y = (s[:, 27 : 27 + len(o.task.low)] - m) / sigma
        p = estimates[ids]
        k = predict(model, u, o)
        predicted = [p]
        if variant:
            predicted = [np.zeros_like(p), basis(x) @ calibrate(u, y, 0), p]
            for gain in [1, 5, 22, 90]:
                predicted.append(p + basis(x) @ calibrate(u, y, k, gain))
        errors = np.array([np.abs(v - z).mean(0) for v in predicted])
        results.append((j, len(z), errors, errors * sigma))
    return results


def average(v, raw=True):
    n = sum(t[1] for t in v)
    return sum(t[1] * t[2 + int(raw)] for t in v) / n


def inspect(model, books, o):
    for key in ["validation", "test"]:
        records = validation(model, read(key, o), books, o, True)
        if key == "validation":
            for part in [False, True]:
                p = [r for r in records if (r[0] in hold) == part]
                print(part, np.round(average(p), 3))
        else:
            for j, n, e, q in records:
                print(j, n, q.round(2))
        print(key, average(records).round(3))


def run(o):
    seed_all(o.seed)
    base = o.base
    books = cards(base)
    dest = base / o.name
    dest.mkdir(exist_ok=True)
    model = Guide(o.task).to(o.device)
    if o.test:
        model.load_state_dict(load_file(dest / "model.safetensors"))
        inspect(model, books, o)
        net = [
            [t.weight.detach().cpu().tolist(), t.bias.detach().cpu().tolist()]
            for t in model.net
            if isinstance(t, nn.Linear)
        ]
        (dest / "layers.json").write_text(
            json.dumps(net, allow_nan=False, separators=(",", ":"))
        )
        return
    src = read("train", o)
    x = gather(src[~np.isin(src[:, 0], hold)], books, o)
    raw = torch.as_tensor(x, device=o.device)
    val = read("validation", o)
    print(len(raw), len(val), sum(t.numel() for t in model.parameters()))
    log = {
        "steps": o.steps,
        "every": o.every,
        "batch": o.batch,
        "seed": o.seed,
        "hold": hold,
        "files": [hash_of(base / (n + ".samples")) for n in ["train", "validation"]],
        "book": hash_of(base / "book.json"),
        "trace": [],
    }
    rng = np.random.default_rng(o.seed)
    opt = torch.optim.AdamW(model.parameters(), lr=0.002, weight_decay=0.023)
    rate = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=0.0022, total_steps=o.steps, pct_start=0.115, cycle_momentum=False
    )
    now = monotonic()
    best = np.inf
    w = list(o.task.weights)
    gain = torch.tensor(w, device=o.device)
    for step in range(1, o.steps + 1):
        idx = torch.as_tensor(rng.integers(len(x), size=o.batch), device=o.device)
        b = raw[idx]
        model.train()
        opt.zero_grad(set_to_none=True)
        pred = model(b[:, 4:31])
        loss = (
            (F.smooth_l1_loss(pred, b[:, 31:], beta=0.3, reduction="none") * gain)
            .sum(1)
            .mean()
        )
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        opt.step()
        rate.step()
        cool.pace(o.device)
        if step % o.every and step != o.steps:
            continue
        v = validation(model, val, books, o)
        q = [
            average([r for r in v if (r[0] in hold) == k], False)[0]
            for k in [False, True]
        ]
        score = float((0.64 * q[0] + 0.36 * q[1]) @ w)
        errors = average(v)[0]
        if score < best:
            best = score
            save_weights(model, dest)
            log["step"] = step
        log["trace"].append(
            {
                "step": step,
                "fit": score,
                "score": errors.tolist(),
                "loss": loss.detach().item(),
            }
        )
        log["sha"] = hash_of(dest / "model.safetensors")
        (dest / "log.json").write_text(json.dumps(log, allow_nan=False) + "\n")
        print(
            step,
            round(monotonic() - now),
            round(score, 4),
            errors.round(2),
            log["step"],
            flush=True,
        )


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("kind", choices=TASKS)
    p.add_argument("--device", default="cuda")
    p.add_argument("--name", default="cut")
    p.add_argument("--test", action="store_true")
    p.add_argument("--seed", type=int, default=124833)
    p.add_argument("--steps", type=int)
    p.add_argument("--batch", type=int, default=1024)
    p.add_argument("--every", type=int)
    args = p.parse_args()
    args.task = TASKS[args.kind]
    args.base = ROOT / "nibs/craft" / args.kind
    args.steps = args.steps or args.task.steps
    args.every = args.every or args.task.every
    run(args)
