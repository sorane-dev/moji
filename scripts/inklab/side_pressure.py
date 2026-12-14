"""Account for changes of local stroke weight under anisotropic compression."""

import argparse
import copy
from functools import lru_cache
import json
from pathlib import Path
import time

import numpy as np
import torch

from blocks import seed_all, save_weights, load_weights, ema_update
from cubic import turn_box
from frame_pressure import Pressure
from frame_fit import extent
from frame_edges import geometry
from pieces_seam import roles
from side_edges import shape_features
from sources import ROOT, hash_of
from swelling import project


def collect(files, seed):
    # Store observations in half precision only. All dot products, losses
    # and fitted parameters use float32.
    train = []
    validation = []
    for p in files:
        with np.load(p) as a:
            x, y, j = a["x"], a["y"], a["index"]
        take = j % 11 == 4
        train.append((x[~take], y[~take]))
        validation.append((x[take], y[take]))
    check = np.random.default_rng(seed).choice(
        sum(len(x) for x, y in validation), 110000, replace=False
    )
    x, y = map(np.concatenate, zip(*train))
    a, b = [np.concatenate(t)[check].astype(np.float32) for t in zip(*validation)]
    return map(torch.from_numpy, (x, y, a, b))


def train(root, seed=344991, steps=24000, batch=2048):
    seed_all(seed)
    aux = root / "side-edges"
    folder = root / "side-pressure"
    folder.mkdir(exist_ok=True)
    manifest = aux / "manifest.json"
    files = json.loads(manifest.read_text())["files"]
    x, y, a, b = collect([aux / z for z in files], seed)
    cfg = dict(
        batch=batch,
        steps=steps,
        seed=seed,
        examples=len(y),
        manifest=hash_of(manifest),
        dim=x.shape[1],
    )
    model = Pressure(cfg["dim"])
    subset = x[torch.randint(len(y), (169000,))].float()
    model.offset.copy_(subset.mean(0))
    model.factor.copy_(subset.std(0).clamp_min(0.045).reciprocal())
    ema = copy.deepcopy(model).eval().requires_grad_(False)
    cfg["parameters"] = sum(p.numel() for p in model.parameters())
    print(cfg, flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=0.0015, weight_decay=0.018)
    t0 = time.monotonic()
    best = 1.0e5
    for j in range(1, steps + 1):
        ids = torch.randint(len(y), (batch,))
        target, w = y[ids].float().T
        pred = model(x[ids].float())
        loss = (torch.sqrt((pred - target).square() + 0.18**2) * w).sum() / w.sum()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.param_groups[0]["lr"] = 0.00012 + 0.00162 * 0.5 * (1.0 + np.cos(j * np.pi / steps))
        opt.step()
        ema_update(ema, model, min(0.992, j / (j + 5.0)))
        if j % 800 == 0 or j in (1, steps):
            with torch.no_grad():
                z = ema(a)

                def report(x):
                    v = (x - b[:, 0]).abs()
                    return [
                        round(float((v[m] * b[m, 1]).sum() / b[m, 1].sum()), 6)
                        for m in [slice(None), a[:, -1] == 0, a[:, -1] > 0]
                    ]

                e = report(z)
                if e[0] < best:
                    save_weights(ema, folder)
                    best = e[0]
                    cfg.update(step=j, mae=e, unchanged=report(0))
                    (folder / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
                print(j, e, round(time.monotonic() - t0, 2), flush=True)
    print("best", cfg, flush=True)


@lru_cache(maxsize=3)
def load(root):
    folder = root / "side-pressure"
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(Pressure(cfg["dim"]), folder / "model.safetensors", "cpu")


def scales(props, q, boxes, origins, basic):
    result = basic.copy()
    turn = q[0] == "⿱"
    for i, (item, key) in enumerate(zip(origins, roles(q))):
        if item["from_char"] is None:
            continue
        ids = props.bank.groups[key]
        j = next(j for j in ids if props.bank.train[j][0] == item["from_char"])
        result[i] = extent(turn_box(boxes[i], turn)) / extent(turn_box(props.bank.box[j, i], turn))
    return result


@torch.inference_mode()
def compensate(net, parts, turn, origins, scale, style):
    result = []
    for j, part in enumerate(parts):
        info, points, norm, w = geometry(part)
        args = shape_features(
            points,
            norm,
            part,
            parts[1 - j],
            scale[j],
            style,
            turn,
            j,
            origins[j]["from_char"] is not None,
        )
        amount = net(torch.from_numpy(args)).numpy().clip(-1.9, 2.2)
        loops = []
        k = 0
        for (ops, p), meta in zip(part, info):
            if meta is not None:
                m = len(meta[1])
                p = project(meta, p, amount[k : k + m])
                k += m
            loops.append((ops, p))
        assert k == len(amount)
        result.append(loops)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--steps", type=int, default=24000)
    train(**vars(ap.parse_args()))
