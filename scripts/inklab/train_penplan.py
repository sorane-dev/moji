"""Learn a layout from lightly and strongly displaced pen samples on CPU."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import time

import numpy as np
from scipy.optimize import linear_sum_assignment
import torch
from torch.nn import functional as F

from blocks import ema_update, save_weights, seed_all
from penplan import Planner, normalize_sketch
from print_data import indices, matrix
from sources import FACES, ROOT
from traces import read, SOURCE_IDS, LENGTH
from trace_fit import batch_lines, integrate, overlap


def teacher(root):
    with np.load(root / "trace/pose.npz") as f:
        names, lines = read(root, "kanjivg", "train")
        assert names == "".join(f["chars"])
        return names, np.split(f["p"], np.cumsum(f["sizes"])[:-1])


def match(a, b, truth):
    # Assign by stroke path shape only for paired training. Retain unmatched
    # paths as input context; no forced match between a split and a joined line.
    def cost(z):
        diff = a[:, None] - z[None, :]
        return np.sqrt(np.mean(np.sum(diff * diff, axis=-1), -1))

    same, flip = cost(b), cost(b[:, ::-1]) + 3.0
    c = np.minimum(same, flip)
    i, j = linear_sum_assignment(c)
    goal = a.copy()
    goal[i] = np.where((same[i, j] <= flip[i, j])[:, None, None], truth[j], truth[j, ::-1])
    weight = np.zeros(len(a), "float32")
    weight[i] = np.interp(c[i, j], [0.0, 9.0, 19.0, 30.0], [1.0, 1.0, 0.22, 0.0])
    return goal, weight


def training(root):
    chars, base = read(root, "kanjivg", "train")
    names, dest = teacher(root)
    assert chars == names
    idx = {c: i for i, c in enumerate(chars)}
    hand, rough = read(root, "tomoe", "train")
    data = [(a, b, np.ones(len(a), "float32"), 0.0) for a, b in zip(base, dest, strict=True)]
    for c, a in zip(hand, rough, strict=True):
        if c not in idx:
            continue
        j = idx[c]
        a = normalize_sketch(a)
        b, w = match(a, base[j], dest[j])
        if w.sum() >= 0.5:
            data.append((a, b, w, 1.0))
    return data


def tensorize(data):
    pts, dest, w, classes = zip(*data)
    u, mask = batch_lines(pts)
    v, _ = batch_lines(dest)
    weights = torch.zeros(mask.shape)
    for row, q in enumerate(w):
        weights[row, : len(q)] = torch.from_numpy(q)
    return u, v, mask, weights, torch.tensor(classes, dtype=torch.float32)


def sampler(data):
    sizes = data[2].sum(1).numpy()
    return [
        np.flatnonzero((sizes >= lo) & (sizes <= hi))
        for lo, hi in [(1, 7), (8, 11), (12, 15), (16, 19), (20, 48)]
    ]


def draw(batch, groups, prob, arrays, rng):
    selected = groups[rng.choice(len(groups), p=prob)]
    idx = rng.choice(selected, batch)
    n = arrays[2][idx].sum(1).max()
    return tuple(t[idx, :n] if t.ndim > 1 else t[idx] for t in arrays)


def error(model, items):
    p, v, mask, w, rough = items
    b, s, n, k = p.shape
    aug = torch.rand(b, 1, 1, 1).square() * (0.87 + 1.38 * rough[:, None, None, None])
    offset = (
        torch.randn(b, 1, 1, k) * 0.85
        + torch.randn(b, 1, 1, k) * (p - 64) / 42.0
        + 0.55 * torch.randn(b, s, 1, k)
        + 0.18 * torch.randn_like(p)
    )
    p = p + offset * aug * mask[:, :, None, None]
    out = model(p, mask, rough)
    w = w / (1 + rough[:, None] * 0.95)

    def mean(values):
        return (w * values.mean((-1, -2))).sum() / w.sum().clamp_min(0.01)

    point = mean(F.smooth_l1_loss(out, v, beta=1.15, reduction="none"))
    d = torch.diff(out, dim=2)
    target = torch.diff(v, dim=2)
    slope = mean(F.smooth_l1_loss(d, target, beta=0.42, reduction="none"))
    # The direction of a short tip matters even if it occupies little ink.
    a = F.normalize(d, eps=0.5, dim=-1)
    t = F.normalize(target, eps=0.5, dim=-1)
    tangent = mean((a - t).square())
    seam = mean(F.smooth_l1_loss(out[:, :, [0, -1]], v[:, :, [0, -1]], beta=0.95, reduction="none"))
    return point + 0.75 * slope + 0.42 * tangent + 0.22 * seam


def checks(root):
    goal = matrix(root, FACES["content"][0])
    validation = {}
    for k, source in enumerate(SOURCE_IDS):
        chars, lines = read(root, source, "val")
        if k:
            lines = [normalize_sketch(x) for x in lines]
        validation[source] = []
        for j in range(0, len(chars), 24):
            p, m = batch_lines(lines[j : j + 24])
            a = torch.from_numpy(goal[indices(chars[j : j + 24]), ..., 0]).float() / 255
            y = F.avg_pool2d(a[:, None], 2)[:, 0]
            validation[source].append((p, m, torch.full((len(p),), float(k)), y))
    return validation


@torch.inference_mode()
def evaluate(model, sets):
    result = {}
    grid = torch.arange(64, dtype=torch.float32) * 2 + 1
    for source, frames in sets.items():
        values = []
        for p, m, z, y in frames:
            out = model(p, m, z) if model is not None else p
            r = (3.41 - 0.048 * m.sum(-1)).clamp(1.95, 3.45).reshape(-1, 1, 1)
            values.append(overlap(integrate(out, grid, r, m), y))
        result[source] = float(torch.cat(values).mean())
    return result


def run(a):
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    data = training(a.root)
    arrays = tensorize(data)
    groups = sampler(arrays)
    prob = np.asarray(list(map(len, groups))) / len(data)
    val = checks(a.root)
    base = evaluate(None, val)
    folder = a.root / "penplan"
    folder.mkdir(exist_ok=True)
    model = Planner(a.d, a.layers, a.heads)
    params = sum(t.numel() for t in model.parameters())
    stats = dict(
        d=a.d,
        layers=a.layers,
        heads=a.heads,
        steps=a.steps,
        batch=a.batch,
        seed=a.seed,
        lr=a.lr,
        parameters=params,
        records=len(data),
        base=base,
        rough=int(arrays[-1].sum()),
        points=LENGTH,
    )
    (folder / "config.json").write_text(json.dumps(stats, indent=1) + "\n")
    print(stats, flush=True)
    ema = deepcopy(model).requires_grad_(False)
    opt = torch.optim.AdamW(
        model.parameters(), lr=a.lr, betas=(0.9, 0.97), weight_decay=0.025, foreach=True
    )
    start, best = 0, 0.0
    state = folder / "resume.pt"
    if a.resume and state.exists():
        pack = torch.load(state, map_location="cpu", weights_only=False)
        start, best = pack["step"], pack["best"]
        model.load_state_dict(pack["model"])
        ema.load_state_dict(pack["ema"])
        opt.load_state_dict(pack["opt"])
        torch.random.set_rng_state(pack["random"])
        rng.bit_generator.state = pack["np"]
    tic = time.monotonic()
    losses = []
    for k in range(start + 1, a.steps + 1):
        opt.param_groups[0]["lr"] = (
            a.lr * min(1.0, k / 360) * (0.2 + 0.8 * (1 + np.cos(np.pi * k / a.steps)) * 0.5)
        )
        opt.zero_grad(set_to_none=True)
        loss = error(model, draw(a.batch, groups, prob, arrays, rng))
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0, error_if_nonfinite=True)
        opt.step()
        ema_update(ema, model, min(0.993, k / (k + 15)))
        losses.append(float(loss.detach()))
        if k % 100 == 0:
            print(
                k,
                "loss",
                round(float(np.mean(losses)), 5),
                "elapsed",
                round(time.monotonic() - tic, 2),
                flush=True,
            )
            losses = []
        if k % a.check == 0 or k == a.steps:
            scores = evaluate(ema, val)
            current = 0.58 * scores["kanjivg"] + 0.42 * scores["tomoe"]
            record = dict(step=k, score=current, **scores)
            with (folder / "history.jsonl").open("a") as f:
                f.write(json.dumps(record) + "\n")
            print(record, flush=True)
            if current > best:
                best = current
                save_weights(ema, folder)
                (folder / "best.json").write_text(json.dumps(record) + "\n")
            torch.save(
                dict(
                    step=k,
                    best=best,
                    model=model.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                    random=torch.random.get_rng_state(),
                    np=rng.bit_generator.state,
                ),
                folder / "new.pt",
            )
            (folder / "new.pt").replace(state)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--steps", type=int, default=18000)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--d", type=int, default=96)
    p.add_argument("--layers", type=int, default=4)
    p.add_argument("--heads", type=int, default=4)
    p.add_argument("--check", type=int, default=600)
    p.add_argument("--lr", type=float, default=0.00082)
    p.add_argument("--seed", type=int, default=124010)
    p.add_argument("--resume", action="store_true")
    run(p.parse_args())
