"""One contrastive experiment per grouping of the 40 training cuts."""

from argparse import ArgumentParser
from copy import deepcopy
from pathlib import Path
from time import monotonic
import json
import math

import numpy as np
import torch

from blocks import seed_all, save_weights, ema_update
from cool import pace
from panel_context import write, read_json
from touch_data import read, DOMAIN
from touch_net import Signature
from sources import ROOT, hash_of


@torch.inference_mode()
def check(model, val, labels):
    predictions = []
    for chunk in val.flatten(0, 1).split(128):
        x = model(chunk.float() / 255.0)[0]
        predictions.append(model.logits(x))
        pace(val.device)
    p = torch.cat(predictions).view(val.shape[0], val.shape[1], -1).cpu().numpy()
    y = labels.cpu().numpy()
    # Avoid giving extra importance to series with more cuts.
    w = np.array([1.0 / (y == t).sum() for t in y])

    def avg(z):
        return float(np.average(z, weights=w))

    hit = avg((p.argmax(2) == y[:, None]).mean(1))
    grouped = avg((p.reshape(len(p), -1, 4, p.shape[-1]).mean(2).argmax(-1) == y[:, None]).mean(1))
    peak = p.max(2)
    truth = p[np.arange(len(p)), :, y]
    ll = avg((np.log(np.exp(p - peak[..., None]).sum(2)) + peak - truth).mean(1))
    return dict(top=hit, four=grouped, nll=ll, score=hit - 0.12 * ll)


def train(a):
    device = a.device
    kind = a.group
    dest = a.out or a.root / ("touch-" + kind)
    dest.mkdir(parents=True, exist_ok=True)
    state = dest / "state.pt"
    if state.exists() and not a.resume:
        raise ValueError("use a new experiment or --resume")
    seed_all(a.seed)
    data, meta, text = read(a.root, "train", kind == "zoom")
    val, _, valid = read(a.root, "val")
    seed = np.random.default_rng(a.seed + 1)
    inds = seed.choice(len(valid), 64, replace=False)
    y = meta["group"] if kind != "cut" else list(range(len(meta["cuts"])))
    keys = meta["series"] if kind != "cut" else meta["cuts"]
    params = dict(classes=len(keys))
    original = Signature(**params).to(device)
    model = deepcopy(original).eval()
    opt = torch.optim.AdamW(original.parameters(), lr=a.lr, weight_decay=0.023)
    settings = dict(
        source=hash_of(a.root / DOMAIN / "training.json"),
        group=kind,
        model=params,
        steps=a.steps,
        lr=a.lr,
        seed=a.seed,
        batch=[a.batch, a.samples],
        labels=keys,
        assign=y,
        parameters=sum(p.numel() for p in model.parameters()),
        check=a.check,
        validation="".join(valid[i] for i in inds),
    )
    if kind == "zoom":
        settings.update(zoom=hash_of(a.root / DOMAIN / "zoom.json"))
    if (dest / "config.json").exists():
        assert settings == read_json(dest / "config.json")
    write(dest / "config.json", settings)
    seen = 0
    best = -1.0e6
    if state.exists():
        ckpt = torch.load(state, map_location=device, weights_only=True)
        seen = ckpt["step"]
        if seen >= a.steps:
            return
        best = ckpt["best"]
        model.load_state_dict(ckpt["ema"])
        original.load_state_dict(ckpt["raw"])
        opt.load_state_dict(ckpt["opt"])
        torch.set_rng_state(ckpt["rng"].cpu())
        if device == "cuda":
            torch.cuda.set_rng_state(ckpt["dev"].cpu())
    print(settings, flush=True)
    x = torch.tensor(data, device=device)
    v = torch.tensor(val[:, inds].copy(), device=device)
    y = torch.tensor(y, device=device)
    label = torch.tensor([sum(j == t for j in meta["group"]) for t in meta["group"]], device=device)
    probs = label.float().rsqrt()
    start = monotonic()
    total = torch.zeros(5, device=device)
    n = 0
    for step in range(seen + 1, a.steps + 1):
        clocks = torch.rand(len(y), device=device).clamp_min(1.0e-5).log() / probs
        faces = clocks.topk(a.batch).indices
        chars = torch.randint(len(text), (a.samples,), device=device)
        patches = x[faces[:, None], chars[None]].flatten(0, 1).float() / 255.0
        target = y[faces].repeat_interleave(a.samples)
        opt.param_groups[0]["lr"] = (
            a.lr
            * min(1.0, step / 240)
            * (0.15 + 0.85 * (1.0 + math.cos(math.pi * step / a.steps)) * 0.5)
        )
        opt.zero_grad(set_to_none=True)
        loss, stats = original.loss(patches, target)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(original.parameters(), 3.0)
        opt.step()
        ema_update(model, original, min(0.993, step / (step + 14)))
        total += stats
        n += 1
        pace(device)
        if step in [1, 10, 50, 100] or step % 200 == 0:
            values = (total / n).cpu().numpy()
            if not np.isfinite(values).all():
                raise ArithmeticError("nonfinite signature")
            print(step, np.round(values, 4), round(monotonic() - start, 2), flush=True)
            total.zero_()
            n = 0
        if step % a.check == 0 or step == a.steps:
            report = dict(step=step, **check(model, v, y))
            if report["score"] > best:
                best = report["score"]
                save_weights(model, dest)
                write(dest / "best.json", report)
            with (dest / "record.jsonl").open("a") as f:
                print(json.dumps(report), file=f)
            print("validation", report, flush=True)
            saved = dict(
                step=step,
                best=best,
                ema=model.state_dict(),
                raw=original.state_dict(),
                opt=opt.state_dict(),
                rng=torch.get_rng_state(),
            )
            if device == "cuda":
                saved.update(dev=torch.cuda.get_rng_state())
            torch.save(saved, dest / "pending.pt")
            (dest / "pending.pt").replace(state)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--group", choices=["series", "cut", "zoom"], default="series")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--seed", type=int, default=36293)
    p.add_argument("--steps", type=int, default=10800)
    p.add_argument("--check", type=int, default=600)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--samples", type=int, default=5)
    p.add_argument("--lr", type=float, default=0.002)
    train(p.parse_args())
