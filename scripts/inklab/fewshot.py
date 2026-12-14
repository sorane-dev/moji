"""Fit a new continuous code to a set of real instances, with frozen flow weights.

No evaluation examples and no recognition model are used here. This is a
few-shot adaptation experiment, not zero-shot synthesis of an unseen character.
"""

from pathlib import Path
import argparse
import math
import time
import numpy as np
import torch

from archive import ROOT, dataset
from kuzu import BIAS, SIGMA, load_scribe
from modes import shrink
from cool import pace


def support_pool(root, holdout=False):
    with np.load(root / "modes" / ("holdout.npz" if holdout else "support.npz")) as sup:
        codes = sup["codes"]
        a = dataset(root, classes=codes.tolist())
        assert a["key"] == sup["key"].item()
        x = a["x"][sup["idx"]]
        assert np.allclose(shrink(x.reshape(-1, 64, 64)), sup["charts"].reshape(-1, 16, 16))
        return codes, x, sup["charts"], a, sup["idx"]


def distances(chart):
    # Compare arrangements while downweighting differences in ink darkness.
    x = chart.reshape(*chart.shape[:2], -1)
    v = x / (1.0e-5 + np.linalg.norm(x, axis=-1, keepdims=True))
    return np.clip(1.0 - v @ v.swapaxes(-2, -1), 0, 2)


def plans(chart, n, policy):
    nclass, m = chart.shape[:2]
    a = np.arange(nclass)[:, None]
    rank = distances(chart)
    seed = np.arange(n)[None, :] % m
    if policy == "one":
        return chart[a, seed]
    if policy == "mean":
        return np.repeat(chart.mean(1, keepdims=True), n, axis=1)
    if policy == "neighborhood":
        ix = rank.argsort(axis=2, kind="stable")
        near = ix[a, seed]
        return (
            0.6 * chart[a, near[..., 0]]
            + 0.25 * chart[a, near[..., 1]]
            + 0.15 * chart[a, near[..., 2]]
        )
    if policy == "central":
        order = rank.mean(-1).argsort(axis=1, kind="stable")
        take = order[:, np.arange(n) % max(1, m // 2)]
        return chart[a, take]
    raise ValueError(policy)


def estimate(net, images, steps=96, batch=56, lr=0.19, seed=1108, report=False):
    # Keep each token optimization independent of all other classes and all
    # classifier parameters. Every class sees equal numbers of noisy views.
    dev = next(net.parameters()).device
    net = net.requires_grad_(False).eval()
    priors = net.code.weight[1:].detach()
    start = priors.mean(0)
    shape = images.shape
    if len(shape) != 4 or shape[-2:] != (64, 64):
        raise ValueError("expected [classes,examples,64,64]")
    n, m = shape[:2]
    rng = np.random.default_rng(seed)
    x = torch.as_tensor(images, dtype=torch.float32, device=dev) / 255
    eps = torch.Generator().manual_seed(seed + 1)
    bank = []
    t0 = time.time()
    for j in range(0, n, batch):
        pack = x[j : j + batch]
        size = len(pack)
        code = torch.nn.Parameter(start[None].repeat(size, 1))
        opt = torch.optim.Adam([code], lr=lr, betas=(0.9, 0.975))
        segments = torch.arange(size, device=dev)
        order = np.concatenate(
            [
                np.stack([rng.permutation(m) for _ in range(size)]).T
                for _ in range((steps + m - 1) // m)
            ],
            0,
        )
        zero = torch.zeros(size, device=dev, dtype=torch.long)
        for k in range(steps):
            selected = torch.as_tensor(order[k], device=dev)
            clean = pack[segments, selected]
            # A mild crop offset regularizes the token. Avoid replacing the
            # stored references or generating any additional writer labels.
            sx, sy = rng.integers(-2, 3, 2)
            clean = clean.roll((int(sy), int(sx)), (1, 2))
            strength = torch.as_tensor(
                rng.uniform(0.92, 1.08, (size, 1, 1)), dtype=torch.float32, device=dev
            )
            norm = (clean * strength - BIAS) / SIGMA
            noise = torch.randn((size, 64, 64), generator=eps).to(dev)
            # More weight on early times, where the code has to provide shape.
            t = (0.025 + 0.72 * torch.rand(size, generator=eps)).to(dev)
            theta = t[:, None, None] * (math.pi / 2)
            sn, cs = theta.sin(), theta.cos()
            state = cs * noise + sn * norm
            velocity = cs * norm - sn * noise
            chart = clean.reshape(size, 16, 4, 16, 4).mean((2, 4))
            chart = chart * (torch.rand((size, 1, 1), generator=eps).to(dev) < 0.24)
            pred = net(state, t, zero[:, None], zero, chart, code[:, None])
            loss = (pred - velocity).square().mean((1, 2)) + 0.00042 * (code - start).square().mean(
                1
            )
            opt.zero_grad(set_to_none=True)
            loss.sum().backward()
            opt.param_groups[0]["lr"] = float(
                lr * (0.12 + 0.88 * math.cos(k / steps * math.pi / 2) ** 2)
            )
            opt.step()
            pace(dev)
        if not torch.isfinite(code).all():
            raise ValueError("non-finite token estimates")
        bank.append(code.detach().cpu().numpy())
        if report:
            print(
                j + size,
                n,
                "rms",
                round(float(code.detach().square().mean().sqrt()), 3),
                "seconds",
                round(time.time() - t0, 1),
            )
    return np.concatenate(bank)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--holdout", action="store_true")
    p.add_argument("--steps", type=int, default=96)
    p.add_argument("--batch", type=int, default=56)
    p.add_argument("--device", default="cpu")
    a = p.parse_args()
    model, cfg = load_scribe(a.root / "modes", a.device)
    codes, x, *_ = support_pool(a.root, a.holdout)
    assert set(codes).isdisjoint(cfg["classes"])
    result = estimate(model, x, steps=a.steps, batch=a.batch, report=True)
    np.savez(
        a.root / "modes" / ("holdout-tokens.npz" if a.holdout else "tokens.npz"),
        codes=codes,
        estimate=result,
        steps=a.steps,
    )
