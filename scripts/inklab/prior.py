"""Transparent controls using the same 16 reference ideographs."""

import numpy as np
import torch
from torch.nn import functional as F

from cool import pace
from print_data import coverage, matrix
from press import rasters, field_loss, content_grid
from sources import FACES

CHOICES = FACES["content"] + FACES["train"]


def to_mask(field):
    return np.rint(255 * np.clip(field + 0.5, 0, 1)).astype("uint8")


def similarities(refs, goal):
    a = refs[..., 0] >= 128
    b = goal[..., 0] >= 128
    return ((a & b).sum((-1, -2)) / np.maximum(1, (a | b).sum((-1, -2)))).mean(-1)


def order_fonts(root, refs, choices=CHOICES):
    examples = np.stack([matrix(root, n)[: len(refs)] for n in choices])
    matches = similarities(examples, refs)
    rank = np.argsort(-matches, kind="stable")
    return [choices[i] for i in rank], matches[rank]


def nearest(root, order, idx):
    # If a cut lacks the requested glyph, use the next ranked donor.
    valid = coverage(root, order)[:, idx]
    assert valid.any(0).all()
    winner = valid.argmax(0)
    result = np.empty((len(idx), 128, 128, 2), "uint8")
    for i in np.unique(winner):
        use = winner == i
        result[use] = matrix(root, order[i])[idx[use]]
    return result, winner


def surface(v):
    # Independent normal offsets for mostly vertical and horizontal stems.
    s = (v[..., 1].float() - 128) / 20
    dy, dx = torch.gradient(s, dim=(1, 2))
    c = (dx.square() + 0.05) / (dx.square() + dy.square() + 0.1)
    return torch.stack([s, c], 1)


def apply_profile(fields, controls):
    grid = content_grid(128).to(fields.device)
    scale, shift, advance = torch.tanh(controls).split(2)
    point = grid * (1.0 + 0.12 * scale[None, None, None]) + shift[None, None, None] * 0.055
    ink, normal = F.grid_sample(
        fields,
        point.expand(len(fields), -1, -1, -1),
        mode="bilinear",
        padding_mode="border",
        align_corners=False,
    ).unbind(1)
    return ink + 2.7 * (normal * advance[0] + (1 - normal) * advance[1])


def calibrate(anchor, target, steps=48):
    # CPU-only optimization is restricted to reference letters, query pixels
    # from the target face never enter this function.
    controls = torch.zeros(6, requires_grad=True)
    base = surface(torch.from_numpy(anchor))
    target = torch.from_numpy(np.asarray(target).copy())
    y = target[..., 0].float() / 255
    dist = (target[..., 1].float() - 128) / 20
    opt = torch.optim.Adam([controls], lr=0.078)
    best = 1.0e8
    for step in range(steps):
        f = apply_profile(base, controls)
        prob = torch.sigmoid(f * 3.1)
        loss = (
            F.binary_cross_entropy_with_logits(f * 2.3, y)
            + 0.16 * F.smooth_l1_loss(f, dist, beta=1.0)
            + 1.8 * (prob.mean((1, 2)) - y.mean((1, 2))).abs().mean()
            + 0.007 * controls.square().mean()
        )
        if loss.item() < best:
            saved = controls.detach().clone()
            best = loss.item()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        for group in opt.param_groups:
            group["lr"] = 0.078 * (1 - 0.92 * step / steps)
        opt.step()
    return saved.numpy()


def correct(frames, controls):
    result = []
    for i in range(0, len(frames), 48):
        v = surface(torch.from_numpy(frames[i : i + 48]))
        result.append(apply_profile(v, torch.as_tensor(controls)).numpy())
    return to_mask(np.concatenate(result))


def invert(net, query, refs, code, steps=32, drift=0.028, lr=0.09):
    """Optimize only one style vector using a small supervised support set."""
    dev = next(net.parameters()).device
    net.eval().requires_grad_(False)
    x = rasters(torch.as_tensor(query, device=dev))
    y = torch.as_tensor(np.array(refs), device=dev)
    code = torch.as_tensor(code, dtype=torch.float32, device=dev)
    adapted = code.clone().requires_grad_(True)
    opt = torch.optim.Adam([adapted], lr=lr)
    best = 1.0e9
    for k in range(steps):
        out = net(x, adapted.expand(len(x), -1))
        loss = field_loss(out, y) + drift * (adapted - code).square().mean()
        if loss.item() < best:
            best = loss.item()
            picked = adapted.detach().clone()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        for g in opt.param_groups:
            g["lr"] = float(lr * (1 - 0.78 * k / steps))
        opt.step()
        pace(dev)
    return picked.cpu().numpy()
