"""Predict ten stroke properties from a subset of other drawings on a new face."""

from pathlib import Path

import numpy as np
from scipy.special import softmax

from panel_context import read_json, write
from ribbon_eye import FOLDER
from ribbon_memory import remember
from ribbon_traits import D, Marks, TRAITS
from sources import hash_of

PENALTIES = [0.001, 0.005, 0.015, 0.05, 0.15, 0.4, 1.0, 3.0, 10.0, 30.0, 100.0]


def link_table(root, name="shared", live=False):
    import torch
    from ribbon_links import Link

    path = root / FOLDER / (name + ".npz")
    if live:
        meta = dict(model="mixture", width=64, features=48)
    else:
        meta = read_json(path.with_suffix(".json"))
        if hash_of(path) != meta["sha"] or meta["traits"] != TRAITS:
            raise ValueError("bad decoder")
        assert hash_of(root / FOLDER / (meta["model"] + "-marks.json")) == meta["registry"]
    model = meta["model"]
    m = Marks(root, model)
    link = Link(meta["features"], meta["width"])
    with np.load(path) as f:
        link.load_state_dict({k: torch.from_numpy(f[k]) for k in f.files})
    net = link.eval()
    mem = remember(m)
    with torch.inference_mode():
        data = np.concatenate([net(x).numpy() for x in torch.from_numpy(mem.props).split(16)])
    folder = root / FOLDER
    path2 = folder / (name + "-map.npy")
    np.save(path2, data)
    write(
        path2.with_suffix(".json"),
        dict(model=model, sha=hash_of(path2), learned=hash_of(path), live=live),
    )
    return data


def regular(train, x, target, ridge, global_style):
    # centred response on the entire available design family, independently
    # per trait, or a single set of weights computed jointly across traits.
    if global_style:
        a = train.reshape(len(train), -1)
        b = x.ravel()
        t = target.reshape(len(target), -1)
        q = a @ a.T / len(b)
        r = a @ b / len(b)
        coef = np.linalg.solve(q + ridge * np.eye(len(a)), r)
        return (coef @ t).reshape(-1, D)
    a = train.transpose(2, 0, 1)
    b = x.T
    t = target.transpose(2, 0, 1)
    q = a @ a.swapaxes(1, 2) / len(x)
    r = a @ b[..., None] / len(x)
    coef = np.linalg.solve(q + ridge * np.eye(len(train)), r).squeeze(-1)
    return np.einsum("df,dfq->qd", coef, t)


class Forecast:
    def __init__(self, root, name="shared", live=False):
        self.root = Path(root)
        self.name = name
        path = root / FOLDER / (name + "-map.npy")
        meta = read_json(path.with_suffix(".json"))
        if not live:
            assert not meta["live"] and hash_of(path) == meta["sha"]
            assert hash_of(root / FOLDER / (name + ".npz")) == meta["learned"]
        self.links = np.load(path)
        self.m = m = Marks(root, meta["model"])
        self.mean, self.sd, self.z = m.plain()
        self.penalty = dict(joint=0.4, single=0.4)

    def attention(self, refs, queries):
        return self.links[queries][:, :, refs].transpose(3, 0, 1, 2)

    def read(self, refs, queries, z):
        s, k, b = self.attention(refs, queries)
        w = softmax(s, -1)
        y = (w * (k * z.T + b)).sum(-1)
        return y, w

    def predict(
        self,
        f,
        plate,
        letters,
        strategies=("mean", "closest", "single", "joint", "link"),
        zref=None,
        ids=None,
    ):
        m = self.m
        refs = m.refs(f, plate) if ids is None else ids
        queries = np.flatnonzero(m.group(letters))
        if np.intersect1d(refs, queries).size:
            raise ValueError("a drawing cannot predict itself")
        if not len(refs):
            raise ValueError("empty reference set")
        z = self.z[f, refs] if zref is None else zref
        n = m.train
        train = self.z[n][:, refs]
        target = self.z[n][:, queries]
        out = {}
        for key in strategies:
            if key == "mean":
                v = np.zeros((len(queries), D))
            elif key == "link":
                v, _ = self.read(refs, queries, z)
            elif key == "closest":
                mask = m.seen[n][:, refs]
                dev = ((train - z) ** 2).mean(-1)
                risk = (dev * mask + 1.4 * (~mask)).mean(1)
                order = risk.argsort()
                use = m.seen[order][:, queries]
                best = order[use.argmax(0)]
                v = self.z[best, queries]
            elif key in ["joint", "single"]:
                v = regular(train, z, target, self.penalty[key], key == "joint")
            else:
                raise ValueError(key)
            out[key] = self.mean[queries] + self.sd[queries] * v.clip(-3.6, 3.6)
        return queries, out
