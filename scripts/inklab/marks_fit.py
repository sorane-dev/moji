"""Recover low-dimensional design changes from support and training pairs only.

Two inverse rendering maps share an em. The body may yield space locally near
the upper right. The mark can travel independently and change size. No stroke
templates and no assumptions about control point correspondence are required.
"""

import argparse
import time
from pathlib import Path
import numpy as np
import torch
from torch.nn import functional as F

from marks_data import SUPPORT, list_faces
from sources import ROOT

SCALE = np.array([4.0, 4.0, 0.067, 0.067, 9.0, 9.0, 10.0, 12.0, 0.155, 0.155], "float32")
CENTER = np.array([119.0, 10.0], "float32")


def mesh(n=64):
    z = (torch.arange(n, dtype=torch.float32) + 0.5) * (128 / n)
    return torch.stack(torch.meshgrid(z, z, indexing="xy"), -1)[None]


def body_distance(p):
    return torch.exp(-((p - p.new_tensor(CENTER)).square().sum(-1, keepdim=True) / (2 * 31.0**2)))


def sample(params, src, coord, focus, centers):
    # Backward mapping from glyph positions to unvoiced and support ink.
    a, b, c, d, e = params[:, None, None].split(2, dim=-1)
    body = coord - a - b * (coord - 64) - focus * c
    mark = coord - d - e * (coord - centers[:, None, None] - d)
    n = src.shape[0]
    point = torch.stack([body, mark], 1).flatten(0, 1)
    warped = F.grid_sample(
        src.reshape(n * 2, 1, 128, 128) + 12, point / 64 - 1, align_corners=False
    )
    return warped.reshape(n, 2, *coord.shape[1:3]) - 12


def objective(params, values, target):
    body, sign = values.unbind(1)
    dist = values.amax(1)
    # A clipped-distance term supplies gradients even before the mark overlaps.
    context = (target >= -8) | (dist >= -8)
    diff = (target - dist).abs().clamp(max=16.0)
    error = context * (diff.square() * 0.011 + diff * 0.06)
    overlap = (torch.sigmoid(body * 0.85) * torch.sigmoid(sign * 0.85)).mean((-1, -2))
    shadow = (torch.sigmoid(dist * 2.25) - torch.sigmoid(target * 2.25)).abs().mean((-1, -2))
    reg = (params**2).mean(1) + 0.6 * (params[:, 8] - params[:, 9]).square()
    return error.mean((-1, -2)) + 1.32 * shadow + 1.1 * overlap + 0.018 * reg


def recover(imgs, rects, steps=72, n=64):
    cnt = len(imgs)
    coord = mesh(n)
    focus = body_distance(coord)
    frames = torch.as_tensor(imgs).clamp(-12.0, 12.0)
    goal = F.avg_pool2d(frames[:, 2:], 128 // n)[:, 0]
    centers = torch.as_tensor(rects.reshape(-1, 2, 2)).mean(1)
    # Second start covers the common high position of the handakuten.
    scale = torch.from_numpy(SCALE)
    initial = torch.zeros((cnt * 2, len(SCALE)))
    initial[cnt:, 6:8] = (torch.tensor([109.0, 17.0]) - centers) / scale[6:8]
    initial[cnt:, 0:2] = torch.tensor([-0.4, 0.4])
    initial[cnt:, 2:4] = -0.48
    initial[cnt:, 4:6] = torch.tensor([-0.6, 0.6])
    initial[cnt:, 8:] = -0.5
    states = initial.requires_grad_(True)
    src = frames[:, :2].repeat(2, 1, 1, 1)
    centers = centers.repeat(2, 1)
    goal = goal.repeat(2, 1, 1)
    best = torch.full((cnt,), float("inf"))
    result = torch.zeros((cnt, len(SCALE)))
    solver = torch.optim.Adam([states], lr=0.12)
    for i in range(steps):
        obs = sample(states * scale, src, coord, focus, centers)
        loss = objective(states, obs, goal)
        with torch.no_grad():
            val, which = loss.reshape(2, -1).min(0)
            candidate = states[which * cnt + torch.arange(cnt)]
            result[val < best] = candidate[val < best]
            best = torch.minimum(best, val)
        solver.zero_grad(set_to_none=True)
        loss.sum().backward()
        solver.param_groups[0]["lr"] = 0.116 * (1 - 0.95 * i / steps)
        solver.step()
        with torch.no_grad():
            states.clamp_(-3.0, 3.0)
    return result.numpy() * SCALE, best.numpy()


def run(root, batch=32):
    tic = time.monotonic()
    folder = root / "marks"
    out = folder / "teacher"
    out.mkdir(parents=True, exist_ok=True)
    data = []
    nums = []
    for part in ["train", "val", "test", "final"]:
        for name in list_faces(part):
            with np.load(folder / (name + ".npz")) as f:
                count = len(f["query"]) if part == "train" else len(SUPPORT)
                assert "".join(f["query"][:4]) == SUPPORT
                data.append(
                    (f["images"][:count].astype("float32") / 32, f["boxes"][f["source"][:count]])
                )
                nums.append((name, count))
    imgs, rects = map(np.concatenate, zip(*data))
    offsets = [0] + np.cumsum([n for _, n in nums]).tolist()
    params = []
    for i in range(0, len(imgs), batch):
        res, err = recover(imgs[i : i + batch], rects[i : i + batch])
        params.append(np.c_[res, err])
        print(
            i, len(imgs), round(float(err.mean()), 5), round(time.monotonic() - tic, 2), flush=True
        )
    all_rows = np.concatenate(params)
    for i, (name, _) in enumerate(nums):
        np.save(out / (name + ".npy"), all_rows[offsets[i] : offsets[i + 1]])
    print(np.round(np.quantile(all_rows, [0.1, 0.5, 0.9], axis=0), 3))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--batch", type=int, default=32)
    run(**vars(p.parse_args()))
