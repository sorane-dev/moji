"""Small bidirectional language model with sound-specific choice sets.

The output is a log-likelihood *adjustment* to a fallback distribution.
It may be combined with a generic distribution or an exemplar's counts.
"""

from pathlib import Path

import numpy as np
import torch
from torch import nn

from blocks import load_weights
from jibo_data import read
from spelling_count import script, Inventory, N_CP
from spelling_data import RADIUS


class Features:
    def __init__(self, tokens):
        self.index = np.zeros(N_CP, np.int32)
        self.index[tokens] = 1 + np.arange(len(tokens))
        self.keys = tokens

    def arrays(self, x):
        return np.stack([self.index[x], script(x)], axis=-1).astype(np.int64)

    @classmethod
    def training(cls, x):
        keys, counts = np.unique(x, return_counts=True)
        return cls(keys[counts >= 18])


class Head(nn.Module):
    def __init__(self, catalog, words, dim=48):
        super().__init__()
        d = dim
        self.window = 2 * RADIUS + 1
        self.word = nn.Embedding(words + 1, d, padding_idx=0)
        self.script_embedding = nn.Embedding(7, d)
        self.target = nn.Embedding(catalog.size, d, padding_idx=0)
        self.form = nn.Embedding(len(catalog.label), d, padding_idx=0)
        self.where = nn.Parameter(torch.empty(1, self.window, d))
        nn.init.normal_(self.where, std=0.39)
        self.register_buffer("indices", torch.tensor(catalog.choices))
        self.register_buffer("valid", torch.tensor(catalog.mask))
        self.context = nn.Sequential(
            nn.LayerNorm(d), nn.Linear(d, 2 * d), nn.SiLU(), nn.Dropout(0.18), nn.Linear(2 * d, d)
        )
        self.q = nn.Linear(d, d)
        self.k = nn.Linear(d, d)
        self.v = nn.Linear(d, d)
        self.merge = nn.Sequential(
            nn.LayerNorm(4 * d),
            nn.Linear(4 * d, 2 * d),
            nn.SiLU(),
            nn.Dropout(0.24),
            nn.Linear(2 * d, d),
            nn.LayerNorm(d),
        )
        self.out = nn.Linear(d, d, bias=False)
        nn.init.normal_(self.out.weight, std=0.013)
        self.scale = d**-0.5

    def forward(self, inputs, label):
        n = len(label)
        tok = inputs[:, :, 0]
        # Drop individual identities while retaining script and position.
        if self.training:
            tok = tok * (torch.rand_like(tok, dtype=torch.float32) > 0.12)
        src = self.word(tok) + self.script_embedding(inputs[:, :, 1]) * 0.65 + self.where
        query = self.target(label)
        center = query[:, None, :]
        h = src + self.context(src + 0.45 * center)
        k = self.k(h).view(n, self.window, 4, -1)
        weights = (self.q(query).view(n, 1, 4, -1) * k).sum(-1) * (self.scale * 2)
        values = self.v(h).view(n, self.window, 4, -1)
        pooled = (weights.softmax(1)[..., None] * values).sum(1).reshape(n, -1)
        encoded = self.merge(torch.cat((query, h[:, RADIUS - 1], h[:, RADIUS + 1], pooled), 1))
        matrix = self.form(self.indices[label])
        y = (self.out(encoded)[:, None, :] * matrix).sum(-1) * self.scale
        return y.masked_fill(~self.valid[label], -10000.0)


def restore(root, folder=None):
    book = Path(folder or root / "spelling-model")
    c = read(book / "config.json")
    vocab = Inventory(root)
    assert c["choices"] == vocab.choices.tolist()
    x = Features(c["tokens"])
    net = Head(vocab, len(x.keys), c["dim"])
    return load_weights(net, book / "model.safetensors", "cpu"), x, vocab, c


@torch.inference_mode()
def predict(net, array, labels, chunk=1536):
    x = torch.as_tensor(array, dtype=torch.long)
    y = torch.as_tensor(labels, dtype=torch.long)
    return (
        torch.cat([net(x[i : i + chunk], y[i : i + chunk]) for i in range(0, len(x), chunk)])
        .cpu()
        .numpy()
    )
