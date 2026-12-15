"""Batched layout examples. The inking objectives load train or validation only."""

import json

import numpy as np
import torch

from nest_data import Data, PARTITIONS
from pieces_data import STYLES
from sources import hash_of
from tree_data import Corpus


def load(d):
    conf = json.loads((d.path / "features.json").read_text())
    assert conf["data"] == d.stamp
    source = d.path / "features.npz"
    assert hash_of(source) == conf["features"]
    with np.load(source) as files:
        return dict(files)


class Batches:
    def __init__(self, root, device="cpu", splits=("train", "val")):
        c = Corpus(root)
        self.c = c
        self.data = [Data(root, style, c) for style in STYLES]
        self.cfg = {d.style: hash_of(d.path / "features.json") for d in self.data}
        self.device = device
        group = []
        for d in self.data:
            f = load(d)
            rows = np.flatnonzero(np.isin(d.records[:, 0], [PARTITIONS.index(s) for s in splits]))
            u = f["classes"][rows]
            tags = np.c_[np.full(len(rows), d.index), rows, d.records[rows, :4]]
            # Point indices into the compact donor table, with layer id.
            lengths = np.where(u >= 0, np.diff(d.offset)[u], 0)
            start = lengths.cumsum(1) - lengths
            sizes = lengths.sum(1)
            offset = np.r_[0, sizes.cumsum()[:-1]]
            ix = np.repeat((d.offset[u] - offset[:, None] - start).ravel(), lengths.ravel())
            ix += np.arange(len(ix))
            local = np.repeat(
                np.tile(np.arange(u.shape[1], dtype=np.uint8), len(u)), lengths.ravel()
            )
            boxes = d.inventory[:, 4:8].astype(np.float32)
            bulk = d.points[:, :2].astype(np.float32)
            ctr = np.repeat((boxes[:, 2:] + boxes[:, :2]) * 0.5, np.diff(d.offset), axis=0)
            ext = np.repeat(boxes[:, 2:] - boxes[:, :2], np.diff(d.offset), axis=0)
            relative = (bulk - ctr) / ext
            view = np.concatenate([f["tokens"][rows], f["profiles"][u]], -1)
            entry = dict(
                tag=tags.astype(np.int32),
                source=(view * (u >= 0)[..., None]).astype(np.float32),
                links=f["links"][rows].astype(np.float32),
                base=f["base"][rows],
                mask=u >= 0,
                target=d.target[rows],
                size=sizes,
                offset=offset,
                layer=local,
                point=ix.astype(np.int32),
                flags=d.points[:, 2].astype(np.uint8),
                xy=relative,
                extent=ext * 0.001,
            )
            group.append(entry)
        group[1]["offset"] += len(group[0]["layer"])
        group[1]["point"] += len(group[0]["xy"])
        self.cpu = {k: np.concatenate([f[k] for f in group]) for k in group[0]}
        self.tags = self.cpu["tag"]
        self.sizes = self.cpu["size"]
        self.tensors = {k: torch.from_numpy(v).to(device) for k, v in self.cpu.items()}
        self.maps = {}
        self.arange = torch.arange(int(self.sizes.max()), device=device)
        self.level = 128
        print(
            "batches", self.tags.shape, sum(v.nbytes for v in self.cpu.values()) // (1024**2), "MiB"
        )

    def cache(self, key):
        if key not in self.maps:
            images = self.c.ink(PARTITIONS[key])[..., 0]
            self.maps[key] = torch.from_numpy(images.copy()).to(self.device)
        return self.maps[key]

    def subset(self, split, deep=None, minimum=2):
        v = (self.tags[:, 2] == PARTITIONS.index(split)) & (self.tags[:, 5] >= minimum)
        if deep is not None:
            v &= self.tags[:, 4] == int(deep)
        return np.flatnonzero(v)

    def sequence(self, ids, batch, rng=None):
        count = max(1, (len(ids) + batch - 1) // batch)
        if rng is None:
            yield from np.array_split(ids, count)
        else:
            # Bucketing by approximate point count limits padding but
            # keeps each update mixed across styles and part counts.
            key = self.sizes[ids] * (0.7 + 0.6 * rng.random(len(ids)))
            groups = np.array_split(ids[key.argsort()], count)
            for n in rng.permutation(len(groups)):
                yield groups[n]

    def batch(self, ids, paths=False, ink=False):
        v = self.tensors
        a = torch.as_tensor(ids, device=self.device)
        z = {k: v[k][a] for k in ("source", "base", "mask", "links", "target")}
        if paths:
            n = int(self.sizes[ids].max())
            ok = self.arange[:n][None, :] < v["size"][a, None]
            ix = v["offset"][a, None] + self.arange[:n][None, :] * ok
            pt = v["point"][ix].long()
            z.update(
                layer=v["layer"][ix].long(),
                xy=v["xy"][pt],
                flags=v["flags"][pt] * ok,
                point=pt,
                extent=v["extent"][pt],
            )
        if ink:
            split = int(self.tags[ids[0], 2])
            assert np.all(self.tags[ids, 2] == split)
            t = v["tag"][a].long()
            z["ink"] = self.cache(split)[t[:, 3], t[:, 0]].float() * (1 / 255.0)
        return z
