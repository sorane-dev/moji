"""Meta-learn which examples to consult for each aspect of a mark.

Links are distilled at build time into an affine response and an attention
weight. The evaluator can display the actual examples used to draw a bar.
"""

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from kana_data import PANEL, SEQUENCE, positions
from ribbon_memory import groups, remember
from ribbon_traits import D, DEVREF


class Link(nn.Module):
    def __init__(self, features, width):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(features, width),
            nn.SiLU(),
            nn.Linear(width, width),
            nn.SiLU(),
            nn.Linear(width, 3),
        )
        nn.init.zeros_(self.net[-1].bias)
        nn.init.normal_(self.net[-1].weight, std=0.016)

    def forward(self, x):
        a, b, c = self.net(x).unbind(-1)
        # Prior: high reliability and consistent widths are useful, and
        # the centreing shift is less predictable than the covariance.
        score = 1.64 * x[..., 3] + 1.8 * x[..., 8] + 0.7 * x[..., 20] + a
        k = x[..., 0] + 0.45 * b
        intercept = 0.5 * x[..., 1] + 0.33 * c
        return torch.stack([score, k, intercept], -1)

    def cost(self, x, z, y):
        scores, k, b = self(x).unbind(-1)
        fixed = k * z + b
        weights = scores.softmax(-1)
        pred = (weights * fixed).sum(-1)
        loss = F.smooth_l1_loss(pred, y, beta=0.34)
        penalty = (weights.detach() * (0.006 * (k - x[..., 0]) ** 2 + 0.016 * b**2)).sum(-1).mean()
        # Penalise suggestions that only work through cancellation with a
        # different reference. Especially helpful when examples are scarce.
        own = ((fixed - y[:, None]) ** 2 + 0.17**2).sqrt()
        risk = (weights * own).sum(-1).mean()
        return loss + penalty + 0.11 * risk


class Lessons:
    def __init__(self, m, dev):
        self.m = m
        self.dev = dev
        self.pool = m.unique
        self.ids = np.arange(len(self.pool))
        self.lookup = np.full(len(PANEL["train"]), -1)
        self.families = groups(PANEL["train"])
        self.z = np.zeros((len(self.lookup), len(self.pool), D), np.float32)
        self.layers = []
        for h, hold in enumerate(self.families):
            table = remember(m, self.pool, hold)
            self.lookup[hold] = h
            self.z[hold] = table.examples[hold][:, self.pool]
            self.layers.append(torch.as_tensor(table.props, device=dev))
        self.lesson = [self.ids[m.seen[i, self.pool]] for i in range(len(self.lookup))]
        self.letter = np.array([SEQUENCE.index(c) for c in m.letter[self.pool]])
        self.w = np.sqrt(m.w)
        self.w /= self.w.sum()
        self.features = self.layers[0].shape[-1]
        self.validation = []
        refs = m.group(DEVREF)
        block = np.flatnonzero(refs | m.group("".join(m.letter[m.control])))
        data = remember(m, block)
        for i in positions("val"):
            q = np.flatnonzero(m.seen[i] & m.group("".join(m.letter[m.control])))
            k = np.flatnonzero(m.seen[i] & refs)
            tasks, traits = np.meshgrid(q, np.arange(D))
            t = tasks.ravel()
            d = traits.ravel()
            values = data.lookup(t, d, k)
            z = data.examples[i, k[None, :], d[:, None]]
            y = data.examples[i, t, d]
            self.validation.append(
                [torch.as_tensor(v, dtype=torch.float, device=dev) for v in [values, z, y]]
            )

    def batch(self, rng, n):
        # Several tasks from the same withheld family share sufficient
        # statistics, while their visible columns and letters can differ.
        j = int(rng.choice(len(self.families), p=np.bincount(self.lookup, self.w)))
        family = self.families[j]
        face = rng.choice(family, n)
        count = int(rng.choice([12, 22, 38, 62, 104, 139]))
        qs = np.empty(n, int)
        ks = np.empty((n, count), int)
        d = rng.integers(D, size=n)
        for f in np.unique(face):
            hit = np.flatnonzero(face == f)
            pool = self.lesson[f]
            q = rng.choice(pool, len(hit))
            rank = rng.random((len(q), len(pool)))
            same = self.letter[pool][None, :] == self.letter[q, None]
            rank[same] = 2.0
            size = min(count, (~same).sum(1).min())
            if size < count:
                ks = ks[:, :size]
                count = size
            k = pool[np.argpartition(rank, count - 1, axis=1)[:, :count]]
            qs[hit] = q
            ks[hit] = k
        assert np.all(self.letter[qs, None] != self.letter[ks])
        z = self.z[face[:, None], ks, d[:, None]]
        y = self.z[face, qs, d]
        tq, td, tk = [torch.as_tensor(v, device=self.dev) for v in (qs[:, None], d[:, None], ks)]
        return (
            self.layers[j][tq, td, tk],
            torch.as_tensor(z, device=self.dev),
            torch.as_tensor(y, device=self.dev),
        )

    @torch.no_grad()
    def check(self, network):
        loss = []
        for values, z, y in self.validation:
            s, k, b = network(values).unbind(-1)
            yhat = (s.softmax(-1) * (k * z + b)).sum(-1)
            loss.append((y - yhat).abs().view(D, -1).mean(1))
        return torch.stack(loss).mean(0).cpu().numpy()
