"""Bootstrap anonymous pen trajectories through differentiable ink coverage.

Only the training split can create teacher trajectories. A Gaussian line
integral is used to align the paths once. The actual letter drawing network
has no Gaussian shape constraint or predefined stroke types.
"""

import argparse
import time
from pathlib import Path
import numpy as np
from PIL import Image
import torch
from torch.nn import functional as F
from print_data import matrix, indices
from traces import read, LENGTH
from sources import FACES, ROOT


def batch_lines(lines, margin=0):
    counts = [len(q) for q in lines]
    k = max(counts) + margin
    m = np.zeros((len(lines), k, LENGTH, 2), "float32")
    for j, row in enumerate(lines):
        m[j, : len(row)] = row
    flags = np.arange(k)[None] < np.array(counts)[:, None]
    return torch.from_numpy(m), torch.from_numpy(flags)


def integrate(xy, coord, radius, flags):
    b, s, k, _ = xy.shape
    dl = torch.linalg.vector_norm(torch.diff(xy, dim=2), dim=-1).clamp_min(0.12)
    w = F.pad(dl, (0, 1)) + F.pad(dl, (1, 0))
    # Rounded end-caps and an antialiasing correction at each end.
    w = w * 0.5
    adjust = (radius * 1.12).expand(b, s, 1)
    w = torch.cat([w[:, :, :1] + adjust, w[:, :, 1:-1], w[:, :, -1:] + adjust], 2)
    mass = (w * flags[:, :, None]).reshape(b, -1, 1) / (2.506628 * radius)
    x, y = xy.reshape(b, -1, 2).split(1, -1)

    def spot(t):
        return (-0.5 * ((t - coord) / radius) ** 2).clamp(min=-19.0).exp()

    field = (mass * spot(y)).transpose(1, 2) @ spot(x)
    return torch.sigmoid((field - 0.43) * 10.0)


def overlap(z, t):
    a = z >= 0.5
    b = t >= 0.5
    return (a & b).sum((1, 2)) / ((a | b).sum((1, 2)) + 1.0e-5)


def estimate(start, flags, target, steps=65):
    truth = torch.as_tensor(target)
    g = truth[..., 0].float() / 255.0
    d = ((truth[..., 1].float() - 128) / 20)[:, None]
    length = torch.linalg.vector_norm(torch.diff(start, dim=2), dim=-1).sum((1, 2))
    sigma = (g.sum((1, 2)) / (2.12 * length.clamp_min(10.0))).clamp(1.85, 3.25)[:, None, None]
    weight = flags[:, :, None, None]
    count = flags.sum(1)
    # Directional regularizer on nearly horizontal or vertical runs only.
    dv = torch.diff(start, dim=2)
    axial = torch.exp(-28 * dv.square() / (0.001 + dv.square().sum(-1, keepdim=True)))
    b, s, n, _ = start.shape
    shift = torch.zeros_like(start, requires_grad=True)
    solver = torch.optim.Adam([shift], lr=0.72)
    coarse = steps // 3
    for k in range(steps + 1):
        if k in (0, coarse):
            scale = 4 if not k else 2
            grid = (torch.arange(128 // scale) + 0.5) * scale
            blur = F.avg_pool2d(g[:, None], scale)[:, 0]
            if not k:
                blur = F.avg_pool2d(blur[:, None], 3, 1, 1)[:, 0]
            radius = sigma + (1.7 if not k else 0.0)
        pos = start + shift * weight
        ink = integrate(pos, grid, radius, flags)
        if not k:
            initial = integrate(pos, torch.arange(64) * 2 + 1, sigma, flags).detach()
        if k == steps:
            return pos.detach().numpy(), [
                v.detach().numpy()
                for v in [initial, ink, blur, overlap(initial, blur), overlap(ink, blur)]
            ]
        # Ink-on-paper attraction plus differential shape/fairness constraints.
        obs = F.grid_sample(d, pos / 64 - 1, align_corners=False, padding_mode="border")[:, 0]
        attraction = (F.softplus((1.98 - obs) * 1.35) * flags[:, :, None]).sum((1, 2)) / (count * n)
        match = ((ink - blur).square()).sum((1, 2)) * scale**2
        amount = F.smooth_l1_loss(ink.mean((1, 2)), blur.mean((1, 2)), beta=0.012, reduction="none")
        delta = torch.diff(shift, dim=2)
        straight = (torch.diff(pos, dim=2) ** 2 * axial).sum((1, 2, 3))
        bending = torch.diff(delta, dim=2).square().sum((1, 2, 3))
        smooth = delta.square().sum((1, 2, 3))
        drift = shift.square().sum((1, 2, 3))
        loss = (
            match / count
            + 68 * amount
            + 13 * attraction
            + (0.034 * drift + 0.47 * smooth + 0.85 * bending + 2.1 * straight) / count
        )
        solver.zero_grad(set_to_none=True)
        loss.mean().backward()
        solver.param_groups[0]["lr"] = 0.64 * (1.0 - 0.93 * max(0, k - coarse) / (steps - coarse))
        solver.step()
        with torch.no_grad():
            shift.clamp_(-15.0, 15.0)


def generate(root, limit=0, batch=24, steps=65, resume=False):
    folder = root / "trace"
    chars, lines = read(root, "kanjivg", "train")
    face = matrix(root, FACES["content"][0])
    labels = indices(chars)
    sizes = np.array([len(x) for x in lines])
    order = np.argsort(sizes, kind="stable")
    if limit:
        order = order[np.linspace(0, len(lines) - 1, limit, dtype=int)]
        if limit > 1:
            order = np.random.default_rng(1244).permutation(order)
    cache = folder / "pose-chunks"
    cache.mkdir(exist_ok=True)
    outputs = [None] * len(chars)
    summary = np.zeros((len(chars), 2))
    tic = time.monotonic()
    for lo in range(0, len(order), batch):
        js = order[lo : lo + batch]
        src, flags = batch_lines([lines[i] for i in js])
        saved = cache / (f"b{batch}-s{steps}-" + str(lo) + ".npz")
        check = not limit and resume and saved.is_file()
        if check:
            with np.load(saved) as f:
                assert np.array_equal(f["index"], js)
                q = f["points"]
                stats = f["metrics"]
        else:
            q, preview = estimate(src, flags, face[labels[js]], steps)
            stats = np.stack(preview[-2:], 1)
            if not limit:
                np.savez(saved, index=js, points=q, metrics=stats)
            if limit or lo // batch % 26 == 0:
                ex = (255 - 255 * np.vstack([np.hstack(v[:10]) for v in preview[:3]])).astype(
                    "uint8"
                )
                Image.fromarray(ex).save(cache / ("inspect-" + str(lo) + ".png"))
        for j, i in enumerate(js):
            outputs[i] = q[j, : sizes[i]]
        summary[js] = stats
        if lo // batch % 4 == 0:
            print(
                lo,
                len(order),
                np.round(stats.mean(0), 3),
                round(time.monotonic() - tic, 1),
                flush=True,
            )
    if not limit:
        np.savez(
            folder / "pose.npz",
            chars=np.array(list(chars)),
            p=np.concatenate(outputs),
            sizes=sizes,
            metrics=summary,
        )
    print("fit", summary[order].mean(0))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--batch", type=int, default=24)
    p.add_argument("--steps", type=int, default=65)
    p.add_argument("--resume", action="store_true")
    generate(**vars(p.parse_args()))
