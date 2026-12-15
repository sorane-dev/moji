"""Meta-learn on new sets of printed letters. No GPU or token embedding."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic
import numpy as np
import torch
from torch.nn import functional as F

from blocks import save_weights
from sources import ROOT, hash_of
from stroke_law import Scale
from stroke_tasks import K, batches, QUANTA


def batch(tasks, rng, count):
    sample = []
    for k in rng.integers(len(tasks), size=count):
        bank = tasks[k]
        ids = rng.choice(len(bank), 40, replace=False)
        mid = rng.integers(0, QUANTA, size=(len(ids), 12))
        x = bank[ids[:, None], mid]
        sample.append(x)
    z = torch.from_numpy(np.stack(sample))
    p = z[:, :16].flatten(1, 2)
    q = z[:, 16:].flatten(1, 2)
    return p[..., :K], p[..., K:], q[..., :K], q[..., K:]


@torch.inference_mode()
def evaluate(net, examples):
    data = []
    for s, z in examples:
        pred = net(s[..., :K], s[..., K:], z[..., :K])
        data.append((pred - z[..., K:]).abs().mean((0, 1)).numpy())
    y = np.stack(data).mean(0)
    return dict(width=float(y[0]), center=float(y[1]), score=float(y[0] + 0.35 * y[1]))


def train(a, folder):
    torch.set_num_threads(1)
    torch.manual_seed(a.seed)
    rng = np.random.default_rng(a.seed)
    data = batches(a.root)
    trainset = [v[1] for v in data["train"].values()]

    def flat(x):
        return torch.from_numpy(x[:, ::4].copy()).flatten(0, 1)[None]

    val = [(flat(s), flat(t)) for s, t in data["val"].values()]
    cfg = dict(width=a.width, hidden=a.hidden, blind=a.blind, penalty=a.penalty)
    model = Scale(**cfg)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr)
    stepper = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=a.steps, eta_min=a.lr * 0.09)
    folder.mkdir(parents=True, exist_ok=True)
    prior = {key: evaluate(Scale(kind=key, blind=a.blind), val) for key in ("constant", "linear")}
    config = dict(
        architecture=cfg,
        batch=a.batch,
        steps=a.steps,
        seed=a.seed,
        lr=a.lr,
        parameters=sum(p.numel() for p in model.parameters()),
        tasks=len(trainset),
        validation=len(val),
        archive=hash_of(a.root / "stroke-tasks/catalog.json"),
        baseline=prior,
    )
    print(config, flush=True)
    (folder / "config.json").write_text(json.dumps(config, indent=1) + "\n")
    start = monotonic()
    average = 0.0
    best = float("inf")
    with (folder / "history.jsonl").open("w") as fp:
        for i in range(a.steps):
            s, t, x, y = batch(trainset, rng, a.batch)
            q = model(s, t, x)
            delta = F.smooth_l1_loss(q, y, reduction="none", beta=0.28)
            loss = delta[..., 0].mean() + 0.35 * delta[..., 1].mean()
            if not torch.isfinite(loss):
                raise ArithmeticError("nonfinite loss")
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 0.75, error_if_nonfinite=True)
            opt.step()
            stepper.step()
            average = 0.98 * average + 0.02 * float(loss.detach())
            if (i + 1) % a.check == 0 or i + 1 == a.steps:
                record = evaluate(model, val) | dict(step=i + 1)
                if record["score"] < best:
                    best = record["score"]
                    save_weights(model, folder)
                    (folder / "best.json").write_text(json.dumps(record, indent=1) + "\n")
                fp.write(json.dumps(record) + "\n")
                fp.flush()
                print(
                    i + 1,
                    *(round(record[k], 5) for k in ("width", "center", "score")),
                    round(average, 5),
                    round(monotonic() - start, 1),
                    flush=True,
                )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--blind", action="store_true")
    p.add_argument("--out", type=Path)
    p.add_argument("--steps", type=int, default=12000)
    p.add_argument("--check", type=int, default=400)
    p.add_argument("--seed", type=int, default=512338)
    p.add_argument("--batch", type=int, default=6)
    p.add_argument("--width", type=int, default=24)
    p.add_argument("--hidden", type=int, default=56)
    p.add_argument("--lr", type=float, default=0.0025)
    p.add_argument("--penalty", type=float, default=0.06)
    a = p.parse_args()
    train(a, a.out or a.root / ("stroke-blind" if a.blind else "stroke-model"))
