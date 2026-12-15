"""Learn changes of a terminal from other occurrences within a typeface.

A two-dimensional request moves the leading part of the curve in its
local frame. The response is conditional on the actual arc and seam.
Zero request is an identity by construction. The pairs are drawn from
printed outlines only. Character labels and KAGE are not model inputs.
"""

import numpy as np
import torch
from torch import nn
from scipy.spatial import cKDTree

from tip_harvest import FAMILIES, STYLE, open_data
from tip_matrix import Matrix, format_query, scaffold, BAND, DIMS
from tip_net import Block, initialize

VIEWS = [[0.23, -1.0], [1.0, 0.0], [1.0, -0.2], [-0.08, 1.0]]
SCALE = 50.0


def leading(v, axis):
    a = (v * axis[:, None]).sum(2)
    weight = torch.softmax(a / 4.0, dim=1)
    return (v * weight[:, :, None]).sum(1)


class Aim(nn.Module):
    def __init__(self, width=128):
        super().__init__()
        self.entry = nn.Linear(16 + DIMS + 4, width)
        self.body = nn.Sequential(Block(width), Block(width), Block(width), nn.LayerNorm(width))
        self.exit = nn.Linear(width, DIMS * 2)
        initialize(self.exit, 0.014)

    def forward(self, form, code, start, move):
        request = move / SCALE
        query = torch.cat((form, code, start / 110.0, request), dim=-1)
        weights = self.exit(self.body(self.entry(query))).reshape(-1, 2, DIMS)
        return (request[:, :, None] * weights).sum(1)


class Jobs:
    def __init__(self, root, device, held=False):
        m = Matrix(root)
        self.stamp = m.stamp
        self.tags = m.tags
        self.device = device
        self.form = np.zeros((len(m.tags), 8), np.float32)
        for i, name in enumerate(FAMILIES):
            if STYLE[i] != held or i == 9:
                continue
            data, info = open_data(root, i)
            if info != m.info["sets"][name]:
                raise ValueError("font collection changed")
            self.form[m.tags[:, 0] == i] = data["feat"]

        def tensor(x):
            return torch.as_tensor(x, dtype=torch.float32, device=device)

        self.key = tensor(format_query(self.form, m.tags[:, 3]))
        self.norm = tensor(m.scale**0.76)
        self.code = tensor(m.code) / self.norm
        self.basis = tensor(m.basis) * self.norm[:, None] * BAND
        self.axis = tensor(np.array(VIEWS)[m.tags[:, 3]])
        self.scaffold = (
            tensor(scaffold(self.form[:, 3], self.form[:, 2]))
            + tensor(m.mean.reshape(97, 2)) * BAND
        )
        self.held = held

    def groups(self, split):
        allowed = (
            (self.tags[:, 2] == split)
            & (np.array(STYLE)[self.tags[:, 0]] == self.held)
            & (self.tags[:, 0] != 9)
        )
        return [np.flatnonzero(allowed & (self.tags[:, 3] == k)) for k in range(4)]

    def neighbours(self, split, count):
        # Nearby shoulders, but not necessarily the same depth. We want to
        # learn how an arc changes as the available reach changes.
        table = np.zeros((len(self.tags), count), np.int32)
        for group in self.groups(split):
            for face in np.unique(self.tags[group, 0]):
                ids = group[self.tags[group, 0] == face]
                f = self.form[ids]
                key = f[:, [3, 5, 7]] * np.array([1.0, 78.0, 78.0])
                k = min(len(ids), count + 1)
                if k < 2:
                    raise ValueError("no pairs")
                index = cKDTree(key).query(key, k=k)[1]
                # Ties in straight stems need not retrieve the query itself.
                index = np.where(
                    index[:, 1:] == np.arange(len(ids))[:, None], index[:, :1], index[:, 1:]
                )
                table[ids] = ids[index[:, np.arange(count) % (k - 1)]]
        return table

    def batch(self, pairs):
        i, j = torch.as_tensor(pairs, dtype=torch.long, device=self.device).T
        a, b = self.code[i], self.code[j]
        f = self.key[i]
        x = self.scaffold[i] + (a @ self.basis).reshape(-1, 97, 2)
        # Keep both openings at the same width. Remove the difference
        # of the linear width terms before setting the goal.
        terrain = self.scaffold[j] - self.scaffold[i]
        extra = torch.stack((terrain[:, :, 0], torch.zeros_like(terrain[:, :, 1])), dim=2)
        y = self.scaffold[i] + extra + (b @ self.basis).reshape(-1, 97, 2)
        axis = self.axis[i]
        start = leading(x, axis)
        move = leading(y, axis) - start
        return (f, a, start, move), x, y, axis


def pairs(rng, groups, neighbours, n):
    i = np.concatenate([rng.choice(g, n // 4) for g in groups])
    choices = rng.random(len(i))
    j = neighbours[i, (choices**2 * neighbours.shape[1]).astype(int)]
    return np.stack([i, j], axis=1)


def apply(model, bank, sample):
    query, x, y, axis = bank.batch(sample)
    z = model(*query)
    change = (z @ bank.basis).reshape(-1, 97, 2)
    goal = leading(x + change, axis) - query[2] - query[3]
    return change, y - x, goal, query[3], axis, x
