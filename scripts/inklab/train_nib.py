"""Learn six cuts of printed Japanese from individual pen gestures."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image
import torch
from torch.nn import functional as F

from blocks import ema_update, save_weights, seed_all
from cool import pace
from nib import Nib, sample_features, CUTS, LABELS, objective
from penplan import load_plan, plan
from print_data import matrix, indices
from sources import ROOT, hash_of
from traces import read, SOURCE_IDS
from trace_fit import batch_lines, overlap
from train_penplan import teacher


def units(root, planner, device, kana_repeat=1):
    chars, base = teacher(root)
    lines = []
    for k, key in enumerate(SOURCE_IDS):
        names, rows = read(root, key, "train")
        if not k:
            assert names == chars
        out = plan(planner, rows, bool(k))
        for i, row in enumerate(out):
            lines.append((chars.index(names[i]), row, base[i] if not k else row, k))
    p, mask = batch_lines([t[1] for t in lines])
    q, _ = batch_lines([t[2] for t in lines])
    ix = torch.tensor([t[0] for t in lines], dtype=torch.long)
    rough = torch.tensor([t[-1] for t in lines], dtype=torch.float32)
    steps = indices(chars)
    # Store the two-channel observations only once per letter and cut.
    ink = torch.stack([torch.from_numpy(matrix(root, face)[steps]) for face in CUTS], 0)
    sets = []
    prob = []
    count = mask.sum(1)
    if kana_repeat > 1:
        short = torch.tensor([ord(chars[v[0]]) < 0x3400 for v in lines])
    for kind in [0, 1]:
        for start, end in [(1, 8), (9, 13), (14, 18), (19, 24), (25, 36)]:
            which = torch.where((count >= start) & (count <= end) & (rough == kind))[0]
            if not len(which):
                continue
            if kana_repeat > 1:
                which = torch.cat([which, which[short[which]].repeat(kana_repeat - 1)])
            n = int(count[which].max())
            samples = [t[which, :n] for t in (p, q, mask)]
            sets.append(tuple(t.to(device) for t in [*samples, ix[which]] + [rough[which]]))
            prob.append(len(which) * (0.61 if kind else 1.0))
    return (
        sets,
        np.array(prob) / sum(prob),
        ink.to(device),
        torch.tensor(LABELS, dtype=torch.float32, device=device),
    )


def sample(data, n, rng, paths=False):
    sets, weights, target, cuts = data
    x, y, m, keys, mode = sets[rng.choice(len(sets), p=weights)]
    dev = x.device
    ix = torch.randint(len(x), (n,), device=dev)
    p = x[ix]
    base = y[ix]
    mask = m[ix]
    selected = mode[ix]
    mix = (torch.rand(n, device=dev) * 1.56 - 0.28).clamp(0, 1)
    z = base + (p - base) * mix[:, None, None, None]
    quality = selected + (1.0 - selected) * 0.48 * mix
    shift = torch.rand(n, 1, 1, 2, device=dev) * 2.8 - 1.4
    scale = 1.0 + (torch.rand(n, 1, 1, 2, device=dev) - 0.5) * 0.046
    # Preserve multi-stroke contact in augmentation except for a small
    # independent variation reflecting the learned path registration error.
    z = (z - 64) * scale + 64 + shift
    noise = torch.randn(n, z.shape[1], 1, 2, device=dev)
    z = z + 0.24 * noise * torch.rand(n, 1, 1, 1, device=dev)
    cut = torch.randint(8, (n,), device=dev) % len(cuts)
    cond = torch.cat([cuts[cut], quality[:, None]], 1)
    refs = target[cut, keys[ix]]
    alpha = refs[..., 0].float() / 255
    distance = (refs[..., 1].float() - 128) / 20
    coord = (torch.arange(128, device=dev) + 0.5) / 64 - 1
    grid = torch.stack(torch.meshgrid(coord, coord, indexing="xy"), -1)
    points = (grid[None] - shift / 64) / scale
    v = torch.stack([alpha, distance + 6.35], 1)
    goal = F.grid_sample(v, points, mode="bilinear", padding_mode="zeros", align_corners=False)
    return ((z, mask) if paths else sample_features(z, mask)), cond, goal[:, 0], goal[:, 1] - 6.35


def validation(root, planner):
    sets = {}
    for k, key in enumerate(SOURCE_IDS):
        chars, rows = read(root, key, "val")
        # 128 evenly distributed characters per input, plus all val kana.
        n = min(128, len(chars))
        ids = np.unique(
            np.r_[
                np.linspace(0, len(chars) - 1, n, dtype=int),
                [i for i, c in enumerate(chars) if ord(c) < 0x3400],
            ]
        ).astype(int)
        idx = indices("".join(chars[i] for i in ids))
        paths = plan(planner, [rows[i] for i in ids], bool(k))
        sets[key] = (
            paths,
            np.stack([matrix(root, t)[idx, ..., 0] for t in CUTS[:2]], 1),
            [0.48, 1.0][k],
        )
    return sets


@torch.inference_mode()
def assess(net, data, dest, stroke=False, brush=False):
    report = {}
    previews = []
    from nib import draw

    for kind, (paths, targets, mode) in data.items():
        if brush:
            from brush import render

            # Fixed initialization. Every model gets the same 40 characters.
            q = np.linspace(0, len(paths) - 1, min(40, len(paths)), dtype=int)
            paths = [paths[i] for i in q]
            targets = targets[q]
            image = (
                render(net, paths, LABELS[:2], mode, 8501 + q, steps=10, batch=20).astype("float32")
                / 255.0
            )
        elif stroke:
            from sweep import render, to_ink

            prediction = render(net, paths, LABELS[:2], mode)
            image = to_ink(prediction).astype("float32") / 255.0
        else:
            prediction = draw(net, paths, LABELS[:2], mode)
            image = (prediction + 0.5).clip(0, 1)
        goals = targets / 255.0
        take = [0, 3, 11, 48, 67, 98, -1, -3] if len(paths) >= 100 else [0, 1, 4, 6, 14, 18, -1, -3]
        for j in range(2):
            report[kind + "-" + str(j)] = float(
                overlap(torch.from_numpy(image[:, j]), torch.from_numpy(goals[:, j])).mean()
            )
            previews.extend([np.hstack(x[take, j]) for x in (image, goals)])
    Image.fromarray(np.rint((1.0 - np.vstack(previews)) * 255.0).astype("uint8")).save(dest)
    return report


def run(a):
    seed_all(a.seed)
    device = a.device
    rng = np.random.default_rng(a.seed)
    root = a.root
    folder = root / a.out
    folder.mkdir(exist_ok=True, parents=True)
    planner = load_plan(root)
    data = units(root, planner, device, 5 if a.brush else 1)
    val = validation(root, planner)
    if a.brush:
        from brush import Brush, loss as brush_loss
        from nib import load_nib

        model = Brush(a.d)
        model.transfer(load_nib(root))
        model = model.to(device)
    elif a.sweep:
        from sweep import Sweep, loss as imprint_loss

        model = Sweep(a.d).to(device)
    else:
        model = Nib(a.d).to(device)
    info = dict(
        seed=a.seed,
        steps=a.steps,
        lr=a.lr,
        batch=a.batch,
        d=a.d,
        cuts=CUTS,
        mapping=LABELS,
        parameters=sum(p.numel() for p in model.parameters()),
        planner=hash_of(root / "penplan/model.safetensors"),
    )
    if a.sweep:
        info.update(decoder="sweep", coarse=a.coarse)
    if a.brush:
        info.update(decoder="brush", kana_repeat=5, initial=hash_of(root / "nib/model.safetensors"))
    print(info, flush=True)
    config = folder / "config.json"
    if (
        a.resume
        and config.exists()
        and info != json.loads(config.read_text()) | {"mapping": LABELS}
    ):
        raise ValueError("configuration changed, choose a new output")
    config.write_text(json.dumps(info, indent=1) + "\n")
    ema = deepcopy(model).requires_grad_(False)
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=a.lr, weight_decay=0.035, betas=(0.9, 0.985), foreach=True
    )
    checkpoint = folder / "resume.pt"
    start = 0
    best = -1.0
    if a.resume and checkpoint.exists():
        state = torch.load(checkpoint, weights_only=False, map_location="cpu")
        start, best = state["step"], state["best"]
        model.load_state_dict(state["model"])
        ema.load_state_dict(state["ema"])
        optimizer.load_state_dict(state["opt"])
        torch.random.set_rng_state(state["random"])
        rng.bit_generator.state = state["np"]
        if device == "cuda":
            torch.cuda.set_rng_state(state["hip"])
        print("resume", start, flush=True)
    tic = time.monotonic()
    losses = []
    for k in range(start + 1, a.steps + 1):
        x, z, goal, d = sample(data, a.batch, rng, a.sweep)
        optimizer.param_groups[0]["lr"] = (
            a.lr * min(1.0, k / 600) * (0.16 + 0.84 * (1 + np.cos(np.pi * k / a.steps)) * 0.5)
        )
        optimizer.zero_grad(set_to_none=True)
        if a.brush:
            loss = brush_loss(model, x, z, goal, d)
        elif a.sweep:
            pred = model(*x, z)
            loss = imprint_loss(pred, *x, goal, d, coarse=k <= a.coarse)
        else:
            pred = model(x, z)
            loss = objective(pred, goal, d)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.5, error_if_nonfinite=True)
        optimizer.step()
        ema_update(ema, model, min(k / (k + 12), 0.995))
        losses.append(loss.detach())
        pace(device)
        if k % 200 == 0 or k == a.steps:
            print(
                k,
                round(float(torch.stack(losses).mean()), 6),
                "elapsed",
                round(time.monotonic() - tic, 2),
                flush=True,
            )
            losses = []
        if k % a.check == 0 or k == a.steps:
            scores = assess(ema, val, folder / ("proof-" + str(k) + ".png"), a.sweep, a.brush)
            record = dict(step=k, score=float(np.mean(list(scores.values()))), **scores)
            print(record, flush=True)
            with (folder / "history.jsonl").open("a") as f:
                f.write(json.dumps(record) + "\n")
            if record["score"] > best:
                best = record["score"]
                save_weights(ema, folder)
                (folder / "best.json").write_text(json.dumps(record) + "\n")
            torch.save(
                dict(
                    step=k,
                    best=best,
                    model=model.state_dict(),
                    ema=ema.state_dict(),
                    opt=optimizer.state_dict(),
                    random=torch.random.get_rng_state(),
                    np=rng.bit_generator.state,
                    hip=torch.cuda.get_rng_state() if device == "cuda" else None,
                ),
                folder / "new.pt",
            )
            (folder / "new.pt").replace(checkpoint)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", default="nib")
    p.add_argument("--steps", type=int, default=18000)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--d", type=int, default=64)
    p.add_argument(
        "--device", choices=["cpu", "cuda"], default="cuda" if torch.cuda.is_available() else "cpu"
    )
    p.add_argument("--check", type=int, default=600)
    p.add_argument("--lr", type=float, default=0.0005)
    p.add_argument("--seed", type=int, default=124013)
    p.add_argument("--resume", action="store_true")
    options = p.add_mutually_exclusive_group()
    options.add_argument("--sweep", action="store_true")
    options.add_argument("--brush", action="store_true")
    p.add_argument("--coarse", type=int, default=1500)
    a = p.parse_args()
    if a.sweep and a.out == "nib":
        a.out = "sweep"
    if a.brush and a.out == "nib":
        a.out = "brush"
    run(a)
