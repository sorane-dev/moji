"""Predict a composition from two whole-character witnesses.

The carriers are full signed distance fields, not rigid glyph parts. The
two coordinates, local threshold, visibility and trust are predicted by a
network. A parallel unrestricted branch is allowed to draw new ink. The
training objective also penalizes losing an interval of ink or paper.
"""

import torch
from torch import nn
from torch.nn import functional as F

from blocks import unpack
from roles import Reader, as_ink, direct_loss
from sections import bands


def ordered(counts, dist, styles):
    j = torch.arange(len(styles), device=styles.device)
    y = counts[j, :, styles].float()
    x = counts[j, :, 1 - styles].float()
    return torch.cat((y, x), 1), dist[j, :, styles]


def section_loss(pred, truth):
    x = bands(torch.sigmoid(4.0 * pred))
    y = bands(truth[..., 0].float() / 255)
    error = x - y

    # Full count at each transverse strip, then longitudinal distribution
    # of those changes. An edge moving into another band is a smaller error.
    def norm(d):
        return (d.square() + 0.04).sqrt().mean() - 0.2

    return norm(error.sum(-1)) + 0.55 * norm(error)


def count_error(pred, truth):
    a = bands(pred).sum(-1)
    b = bands(truth).sum(-1)
    return abs(a - b).mean((-1, -2))


class Transfer(Reader):
    def __init__(self, d=40, warp=True, counts=True):
        super().__init__(d, False, True)
        self.warp = warp
        self.counts = counts
        if counts:
            self.hprof = nn.Linear(16, d, bias=False)
            self.vprof = nn.Linear(16, d, bias=False)
        if warp:
            self.coarse = nn.Linear(d, 4)
            self.local = nn.Linear(d, 9)
            nn.init.normal_(self.coarse.weight, 0, 0.002)
            nn.init.normal_(self.local.weight, 0, 0.014)
            nn.init.zeros_(self.coarse.bias)
            nn.init.zeros_(self.local.bias)
            grid = (torch.arange(128, dtype=torch.float32) - 63.5) / 64.0
            yy, xx = torch.meshgrid(grid, grid, indexing="ij")
            self.register_buffer("plane", torch.stack([xx, yy], -1), persistent=False)

    def shift(self, h, flags, source):
        # Displacements in the printed 128 square. Coarse motion rebalances
        # the two characters. A finer offset follows their local bending.
        n = len(h)
        coarse = h.reshape(n, 8, 4, 8, 4, -1).mean((2, 4))

        def lift(x, k):
            return F.interpolate(
                x.permute(0, 3, 1, 2), size=(k, k), mode="bilinear", align_corners=False
            )

        base = lift(self.coarse(coarse), 32)
        fine = self.local(h).permute(0, 3, 1, 2)
        # dx0 dy0 dx1 dy1, one pair for each held-out role.
        field = 17.0 * torch.tanh(base * 0.38) + 3.5 * torch.tanh(fine[:, :4])
        up = F.interpolate(
            torch.cat((field, fine[:, 4:]), 1),
            size=(128, 128),
            mode="bilinear",
            align_corners=False,
        )
        delta = up[:, :4].reshape(n * 2, 2, 128, 128).permute(0, 2, 3, 1)
        grid = self.plane + delta / 64.0
        image = source.float().reshape(n * 2, 1, 128, 128) / 20.0
        moved = F.grid_sample(
            image, grid, mode="bilinear", padding_mode="zeros", align_corners=False
        )
        moved = moved.reshape(n, 2, 128, 128) - 6.4
        # There may be overlaps or a gap. Each witness can be invisible,
        # and both may contribute at the same pixel.
        axis = torch.lerp(
            self.plane[..., :1].permute(2, 0, 1),
            self.plane[..., 1:].permute(2, 0, 1),
            flags[:, 0, None, None],
        )
        spans = torch.stack((axis, -axis), 1)
        erase = 12.5 * torch.sigmoid(6.0 * spans - 1.7 + up[:, 4:6] * 1.75)
        nib = 1.7 * torch.tanh(up[:, 6:8])
        fields = moved + nib - erase
        carrier = (fields * 2.0).logsumexp(1) * 0.5
        confidence = torch.sigmoid(up[:, 8])
        return carrier, confidence, field, fields

    def forward(self, feat, flags, count, source):
        h, z = super().prepare(feat, flags)
        if self.counts:
            # Profiles remain present along an entire row/column. They
            # encode how much separates strokes, not only the mean ink.
            horizontal = count[:, :, 0].transpose(1, 2).flatten(2)
            vertical = count[:, :, 1].transpose(1, 2).flatten(2)
            h = h + 0.38 * (self.hprof(horizontal)[:, :, None] + self.vprof(vertical)[:, None])
        h = self.features(h, z)
        direct = unpack(self.last(h), 4)[..., 0]
        if not self.warp:
            return (direct,)
        carrier, w, field, fields = self.shift(h, flags, source)
        result = torch.lerp(direct, carrier.clamp(-3.8, 4.0), w)
        return result, direct, carrier, w, field, fields


def loss(result, y, count_penalty):
    value = direct_loss(result[0], y)
    if count_penalty:
        value = value + count_penalty * section_loss(result[0], y)
    if len(result) > 1:
        _, direct, carrier, w, field, _ = result
        # Prevent a permanently closed trust gate. Auxiliary supervision is
        # local and uses the same complete target, no component masks.
        auxiliary = direct_loss(direct, y) + direct_loss(carrier.clamp(-5.0, 5.0), y)
        bending = sum(field.diff(dim=j).square().mean() for j in (-1, -2))
        size = field.square().mean()
        value = value + 0.19 * auxiliary + 0.004 * bending + 0.00012 * size
    return value


@torch.inference_mode()
def render(net, inputs):
    results = net(*inputs)
    return tuple(as_ink(u) for u in results[:3])
