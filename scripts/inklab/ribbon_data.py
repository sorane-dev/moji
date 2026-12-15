"""Layered synthetic strokes, with and without the ink that crosses them.

The learner starts from a roughly indicated span. In the local coordinate
system its nominal initial and final points are (14,24) and (82,24).
Neither end, nor the shape in between, is supplied exactly.
"""

from pathlib import Path

import torch

W, H = 96, 48
START, END = 14, 82
RANGE = END - START
FOLDER = "ribbons"


def mesh(device):
    x = torch.arange(W, device=device, dtype=torch.float).reshape(1, W, 1) + 0.5
    y = torch.arange(H, device=device, dtype=torch.float).reshape(1, 1, H) + 0.5
    return x, y


def paint(n, device, plates=None):
    x, y = mesh(device)
    draw = torch.rand(110, n, 1, 1, device=device)

    def u(i, a=0.0, b=1.0):
        return a + draw[i] * (b - a)

    straight = (u(0) < 0.23).float()
    block = (u(1) < 0.4).float()
    start = u(2, 5, 24)
    end = u(3, 72, 91)
    t = (x - start) / (end - start)
    v = t.clamp(0, 1)
    margin = torch.minimum(x - start, end - x)
    base = u(4, -5.2, 5.2)
    tilt = u(5, -10.0, 10.0)
    bend = u(6, -6.0, 8.0) + u(7, -2.0, 2.0)
    wave = u(8, -3.0, 3.0)
    height = (0.46 + draw[9] * 2.41).exp()
    center = (
        H / 2
        + base
        + (v - 0.5) * tilt
        + (1 - straight) * 4 * v * (1 - v) * (bend * 0.72 + (2 * v - 1) * wave)
    )
    main = height * (
        1.0 + (1 - block) * (u(10, -0.66, 0.66) * (v - 0.5) + u(11, -0.28, 0.23) * v * (1 - v) * 4)
    )
    slope = torch.zeros_like(center)
    rounded = torch.zeros_like(center)
    capweight = torch.ones_like(center)
    for j, q, sign in [(12, x - start, 1.0), (21, end - x, -1.0)]:
        extent = u(j, 2.0, 9.0) + height * u(j + 1, 0.0, 0.49)
        bell = (-0.5 * ((q - 0.48 * extent) / (0.5 * extent)).square()).exp()
        hook = (1 - straight) * u(j + 2, -0.36, 0.36) * (height + 6.0) * bell
        center = center + hook
        main = main * (1.0 + (1 - block) * u(j + 3, -0.42, 0.96) * bell)
        slope = slope + (q < 24).float() * u(j + 4, -0.68, 0.68) * sign * (
            1 - block * (u(j + 5) < 0.65).float()
        )
        roundness = (u(j + 6) < 0.5).float() * u(j + 7, 0.6, 1.0)
        rounded = rounded + roundness * (q < 18).float()
        capweight = capweight * (
            1.0 - (1.0 - block) * u(j + 8, 0.0, 0.55) * (1 - q.clamp(0, 4.0) * 0.25)
        )
    thick = (main * capweight).clamp(1.1, 21.5)
    diff = y - center
    along = margin + slope * diff
    half = thick * 0.5
    roundcap = half - ((half - along).relu().square() + diff.square() + 1e-6).sqrt()
    chisel = torch.minimum(along, half - diff.abs())
    edge = roundcap * rounded + (1.0 - rounded) * chisel
    softness = u(31, 0.63, 1.44)
    target = (edge * softness + 0.5).clamp(0.0, 1.0)

    # Independent ink that can cross the stroke, end on it, or follow it.
    # Both masks remain known even over the fully opaque region.
    rest = torch.zeros_like(target)
    for layer in range(3):
        j = 32 + layer * 10
        active = (u(j) < [0.88, 0.39, 0.11][layer]).float()
        vx = (
            u(j + 1, 11.0, 85.0)
            + (y - 24) * u(j + 2, -0.98, 0.98)
            + u(j + 3, -0.013, 0.013) * (y - 24).square()
        )
        width = height * u(j + 4, 0.44, 1.39) + u(j + 5, 0.3, 5.0)
        width = width * (1.0 + (y - 24) * u(j + 6, -0.016, 0.016))
        section = width * 0.5 - (x - vx).abs()
        edge1 = u(j + 7, -30.0, 17.0)
        edge2 = u(j + 8, 26.0, 72.0)
        r = torch.minimum(section, torch.minimum(y - edge1, edge2 - y))
        rest = torch.maximum(rest, active * (r * softness + 0.5).clamp(0.0, 1.0))
    for layer in range(2):
        j = 62 + layer * 10
        active = (u(j) < 0.68).float()
        z = (
            center
            + (1.0 - 2 * layer) * (height * 0.74 + u(j + 1, 6.0, 23.0))
            + (v - 0.5) * u(j + 2, -7.0, 7.0)
        )
        size = height * u(j + 3, 0.35, 1.12) + u(j + 4, 0.2, 2.3)
        r = torch.minimum(
            size * 0.5 - (y - z).abs(),
            torch.minimum(x - u(j + 5, -12.0, 58.0), u(j + 6, 54.0, 116.0) - x),
        )
        rest = torch.maximum(rest, active * (r * softness + 0.5).clamp(0.0, 1.0))
    if plates is not None:
        ids = torch.randint(0, len(plates), (n,), device=device)
        a = plates.index_select(0, ids)
        rest = torch.maximum(rest, a * (u(83) < 0.28).float())
    # Vary the grey response at the edges of the observed image only.
    ink = 1.0 - (1.0 - target) * (1.0 - rest)
    power = u(84, 0.76, 1.41)
    ink = ink.pow(power)
    return ink, target, rest, center.squeeze(-1), thick.squeeze(-1)


def sample_background(root, device):
    from kana_data import read, positions, index
    from panel_context import PLATES

    # Use only training cuts and only characters that can be shown
    # to the generator at test time.
    z = read(Path(root))[positions("train")][:, index(PLATES["both"])].reshape(-1, 128, 128)
    data = torch.as_tensor(z, device=device, dtype=torch.float) / 255.0
    return torch.cat(
        [
            data[:, j : j + H, i : i + W].transpose(1, 2)
            for j, i in [(0, 16), (25, 0), (40, 16), (52, 32), (80, 12)]
        ]
    )
