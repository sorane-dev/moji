"""Blend velocities of a single-glyph and a full-block model in one trajectory.

MultiDiffusion motivates a spatially weighted least-squares consensus. The
pointwise optimum is a weighted mean of velocities. It need not be the score
of a normalized product density. Neither a join curve nor OCR is supplied.
"""

import numpy as np
import torch
from torch import nn


class Consensus(nn.Module):
    def __init__(self, one, pair, width=12.0, off=5.0, slope=5.0):
        super().__init__()
        self.one = one
        self.pair = pair
        # Piecewise transition uses pixel centers at j+.5. Unknown contact
        # uses the mean width for the unconditional guidance branch.
        dist = torch.arange(128, dtype=torch.float32).add(0.5).sub(64).abs()
        margin = torch.tensor([0.5 * (off + width), off, width])
        blend = (0.5 + (margin[:, None] - dist[None, :]) / (2 * slope)).clamp(0.0, 1.0)
        mask = blend.square() * (3 - 2 * blend)
        self.register_buffer("mask", mask[:, :, None].to(next(one.parameters()).device))

    def forward(self, x, t, y, b, chart, embedding=None, contact=None):
        assert embedding is None and contact is not None and y.shape[1] == 2
        pair, alone = chart.split(16, dim=-1)
        # Both conditional and null branches use the selected window.
        if len(contact) % 2 == 0:
            # In guided sampling the second half has zero contact. Applying
            # the unconditional model with the same spatial weights avoids
            # a negative mixture coefficient at the margin.
            half = len(contact) // 2
            vc = torch.cat(
                (contact[:half], torch.where(contact[half:] == 0, contact[:half], contact[half:]))
            )
        else:
            vc = contact
        w = self.mask[vc]
        a = self.one(
            x.reshape(-1, 64, 64),
            t.repeat_interleave(2),
            y.reshape(-1, 1),
            b.repeat_interleave(2),
            alone.reshape(-1, 16, 16),
        ).reshape_as(x)
        z = self.pair(x, t, y, b, pair, contact=contact)
        return a * (1 - w) + z * w


def single_charts(bank, y, seeds, book=0):
    return np.stack(
        [
            np.vstack(
                [
                    bank.lookup(int(token), int(s) * 2 + i + 374600, book)[0]
                    for i, token in enumerate(row)
                ]
            )
            for s, row in zip(seeds, y, strict=True)
        ]
    )


def paired_charts(bank, y, seeds, book=0, condition=None):
    groups = [
        bank.lookup(tokens, int(s), book, condition) for s, tokens in zip(seeds, y, strict=True)
    ]
    joint, signal, idx = map(np.asarray, zip(*groups))
    separate = single_charts(bank.single, y, seeds, book)
    return np.concatenate([joint, separate], 2), signal, idx
