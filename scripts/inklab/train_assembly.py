"""Training and validation of component-conditional fields. Never load test inputs."""

import argparse
import copy
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image
import torch

from assembly import Assemble, objective, read_inputs, detach_roles
from blocks import seed_all, save_weights, ema_update
from cool import pace
from pieces_data import Pieces
from sources import ROOT


def collect(index, split, device, subset=0):
    columns = []
    for i in (0, 1):
        rows = read_inputs(index, i, split)
        if subset:
            perm = np.random.default_rng(75103).permutation(len(rows[0]))[:subset]
            rows = [v[perm] for v in rows]
        columns.append(rows)
    return tuple(torch.from_numpy(np.concatenate(m)).to(device) for m in zip(*columns))


@torch.inference_mode()
def validate(model, stream, batch, device, out):
    source, flags, target = stream
    stats = []
    imgs = []
    for i in range(0, len(source), batch):
        x = source[i : i + batch].to(device)
        z = flags[i : i + batch].to(device)
        a = target[i : i + batch, ..., 0].to(device)
        pred, guide, _ = model(x, z)

        def iou(y):
            b = a >= 128
            return (y & b).sum((1, 2)) / (y | b).sum((1, 2)).clamp_min(1)

        stats.append(
            torch.stack(
                [
                    iou(pred >= 0),
                    iou(guide >= 0.5),
                    iou(x[:, 1].amax(1) >= 128),
                    iou(x[:, 0].amax(1) >= 128),
                ],
                1,
            )
            .cpu()
            .numpy()
        )
        for k in [0, len(source) // 2]:
            if i == k:
                n = min(7, len(a))
                blocks = [
                    x[:n, 0].amax(1).float() / 255,
                    x[:n, 1].amax(1).float() / 255,
                    guide[:n],
                    (0.5 + pred[:n]).clamp(0, 1),
                    a[:n].float() / 255,
                ]
                imgs.append(
                    torch.stack(blocks, 0)
                    .cpu()
                    .numpy()
                    .transpose(0, 2, 1, 3)
                    .reshape(5 * 128, n * 128)
                )
        pace(device)
    Image.fromarray(np.rint((1 - np.vstack(imgs)) * 255).astype("uint8")).save(out)
    return dict(
        zip(("net", "warp", "borrow", "standalone"), map(float, np.concatenate(stats).mean(0)))
    )


def train(a):
    seed_all(a.seed)
    stream = np.random.default_rng(a.seed)
    folder = a.out or a.root / "assembly"
    folder.mkdir(parents=True, exist_ok=True)
    data = Pieces(a.root)
    device = a.device
    dev = device if a.resident else "cpu"
    x, z, y = collect(data, "train", dev)
    val = collect(data, "val", "cpu", 192)
    net = Assemble(a.d).to(device)
    ema = copy.deepcopy(net).requires_grad_(False).eval()
    optim = torch.optim.AdamW(
        net.parameters(), lr=a.lr, betas=(0.9, 0.975), weight_decay=0.015, foreach=True
    )
    cfg = dict(
        d=a.d,
        seed=a.seed,
        steps=a.steps,
        batch=a.batch,
        lr=a.lr,
        hide=a.hide,
        train=len(y),
        params=sum(p.numel() for p in net.parameters()),
    )
    offset = 0
    best = -1.0
    if a.resume:
        state = torch.load(folder / "resume.pt", weights_only=True, map_location=device)
        assert state["cfg"] == cfg
        net.load_state_dict(state["net"])
        ema.load_state_dict(state["ema"])
        optim.load_state_dict(state["opt"])
        offset = state["step"]
        stream.bit_generator.state = state["rng"]
        best = state["best"]
    (folder / "config.json").write_text(json.dumps(cfg, indent=1))
    print("training", device, cfg)
    clock = time.time()
    running = 0.0
    count = 0
    for step in range(offset + 1, a.steps + 1):
        sel = stream.integers(len(x), size=a.batch)
        idx = torch.as_tensor(sel, device=dev)
        hide = torch.as_tensor((stream.random((a.batch, 2)) < a.hide), device=device)
        inputs = detach_roles(x[idx].to(device), z[idx].to(device), hide)
        target = y[idx].to(device)
        pred = net(*inputs)
        loss = objective(pred, target)
        lr = a.lr * min(1.0, step / 600) * (0.15 + 0.85 * np.cos(step / a.steps * np.pi / 2) ** 2)
        for g in optim.param_groups:
            g["lr"] = float(lr)
        optim.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        optim.step()
        if step % 4 == 0:
            ema_update(ema, net, min(0.979, 1 - 4 / (step + 5)))
        pace(device)
        running += loss.item()
        count += 1
        if step in [1, 20, 100] or step % 200 == 0 or step % a.check == 0:
            print(step, "loss", round(running / count, 5), "elapsed", round(time.time() - clock, 2))
            if not np.isfinite(running):
                raise ValueError("invalid loss")
            running = 0.0
            count = 0
        if step % a.check == 0 or step == a.steps:
            metrics = validate(ema, val, a.batch, device, folder / ("sample-" + str(step) + ".png"))
            row = dict(step=step, **metrics, device=device, seconds=round(time.time() - clock, 2))
            with (folder / "history.jsonl").open("a") as f:
                print(json.dumps(row), file=f)
            print(row)
            if row["net"] > best:
                best = row["net"]
                save_weights(ema, folder)
                (folder / "best.json").write_text(json.dumps(row))
            temp = folder / "resume.tmp"
            torch.save(
                dict(
                    cfg=cfg,
                    net=net.state_dict(),
                    ema=ema.state_dict(),
                    opt=optim.state_dict(),
                    best=best,
                    step=step,
                    rng=stream.bit_generator.state,
                ),
                temp,
            )
            temp.replace(folder / "resume.pt")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--batch", type=int, default=24)
    p.add_argument("--steps", type=int, default=18000)
    p.add_argument("--lr", type=float, default=0.00043)
    p.add_argument("--seed", type=int, default=64015)
    p.add_argument("--d", type=int, default=48)
    p.add_argument("--check", type=int, default=500)
    p.add_argument("--hide", type=float, default=0.16)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--resident", action="store_true")
    train(p.parse_args())
