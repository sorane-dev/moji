"""Message passing within contours, between their facing edges and across a glyph."""

import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from blocks import load_weights
from graph_data import integer_features
from outline_data import links
from outline_net import SCALE, normalize


class Exchange(nn.Module):
    def __init__(self, d, width=16, rays=6):
        super().__init__()
        self.norm = nn.LayerNorm(d)
        self.send = nn.Linear(d, width)
        self.gate = nn.Linear(11, width)
        self.change = nn.Sequential(
            nn.Linear(d * 3 + (rays + 2) * width, d), nn.SiLU(), nn.Linear(d, d)
        )
        self.dropout = nn.Dropout(0.038)

    def forward(self, h, local, other, edges, means):
        prev, nxt = local
        index, following, alpha, ok = other
        z = self.norm(h)
        short = self.send(z)
        # Barycentric interpolation on the first edge crossed in each direction.
        across = torch.lerp(short[index], short[following], alpha)
        across = across * (ok * torch.sigmoid(self.gate(edges)))
        groups = []
        for ids, count in means:
            combined = z.new_zeros((len(count), short.shape[1])).index_add_(0, ids, short)
            groups.append((combined / count)[ids])
        update = self.change(torch.cat((z, z[prev], z[nxt], across.flatten(1), *groups), 1))
        return h + self.dropout(update)


class OutlineGraph(nn.Module):
    def __init__(self, width=112, depth=3, rays=6):
        super().__init__()
        self.embed = nn.Sequential(
            nn.Linear(107 + 11 * rays, width), nn.SiLU(), nn.Linear(width, width)
        )
        self.blocks = nn.ModuleList([Exchange(width, rays=rays) for _ in range(depth)])
        self.head = nn.Sequential(
            nn.LayerNorm(width), nn.Linear(width, width), nn.SiLU(), nn.Linear(width, 6)
        )

    def forward(self, features, edges, links, targets, means):
        other = (targets, links[1][targets], edges[..., 4:5], edges[..., 10:11])
        h = self.embed(torch.cat([features, edges.flatten(1) * 2], 1))
        for block in self.blocks:
            h = block(h, links, other, edges, means)
        return self.head(h)


def aggregate(bound):
    group = bound.astype("int64").cumsum() - bound
    return torch.from_numpy(group), torch.tensor(np.bincount(group)[:, None], dtype=torch.float32)


def tensors(feat, edges, idx, ends, last):
    primary = tuple(torch.from_numpy(k) for k in links(ends))
    return (
        torch.from_numpy(feat.astype("float32", copy=False)),
        torch.from_numpy(edges.astype("float32", copy=False)),
        primary,
        torch.from_numpy(idx.astype("int64", copy=False)),
        (aggregate(ends), aggregate(last)),
    )


def load_graph(folder):
    folder = Path(folder)
    meta = json.loads((folder / "config.json").read_text())
    model = load_weights(
        OutlineGraph(meta["width"], meta["depth"], meta.get("rays", 6)),
        folder / "model.safetensors",
        "cpu",
    )
    with np.load(folder / "stats.npz") as table:
        stats = {k: table[k] for k in table}
    return model, stats


@torch.inference_mode()
def apply_graph(model, face, feat, b, idx, edges, ends, offset):
    net, info = model
    x = normalize(feat, face, info["mu"], info["sd"])
    linear = b @ info["reg"][face]
    out = []
    last = np.zeros_like(ends)
    last[offset[1:] - 1] = True
    start = 0
    while start + 1 < len(offset):
        stop = int(
            np.clip(np.searchsorted(offset, offset[start] + 8192), start + 1, len(offset) - 1)
        )
        a = offset[start]
        sl = slice(a, offset[stop])
        out.append(net(*tensors(x[sl], edges[sl], idx[sl] - a, ends[sl], last[sl])).numpy())
        start = stop
    shifts = linear + SCALE * np.concatenate(out)
    return linear.reshape(-1, 3, 2), shifts.reshape(-1, 3, 2)


def predict_graph(model, face, p, on, ends):
    feat, base, idx, edge = integer_features(p, on, ends)
    return apply_graph(model, face, feat, base, idx, edge, ends, np.array([0, len(p)]))


def predict_spacing(root, model, face, p, on, ends):
    from align import project
    from spacing_data import closest, policy

    coord = np.rint(p).astype("float32")
    feat, base, idx, edge = integer_features(coord, on, ends)
    ix, v, _ = closest(coord, on, ends, policy(root, face))
    all_idx = np.column_stack([idx, ix])
    all_edge = np.concatenate([edge, v], 1)
    basic, out = apply_graph(
        model,
        face,
        feat.astype("float16"),
        base,
        all_idx,
        all_edge.astype("float16"),
        ends,
        np.array([0, len(p)]),
    )
    table = json.loads((root / "outline/alignment.json").read_text())
    return basic, project(table, face, coord, ends, out)
