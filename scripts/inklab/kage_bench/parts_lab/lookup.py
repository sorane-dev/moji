"""Indexed nearest neighbors. Rank component identities and retain their KAGE programs."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from cool import pace
from sources import hash_of
from torch.nn import functional as F

from . import HOME
from .encoder import encode, restore

METHODS = ("overlap", "soft", "learned", "blend")


def index(model, device, out):
    arr = np.load(HOME / "dictionary.npz")["ink"]
    net = restore(model, device)
    bank = encode(net, arr)
    np.savez(
        out,
        bank=bank,
        model=hash_of(model / "model.safetensors"),
        dictionary=hash_of(HOME / "dictionary.npz"),
    )
    print("index", bank.shape, out, flush=True)


def soft(a):
    # A stronger geometric control. Downsample before cosine similarity.
    return F.normalize(F.avg_pool2d(a[:, None].float(), 2).flatten(1), dim=1)


class Library:
    def __init__(self, device="cpu", model=HOME / "model", idx=HOME / "index.npz"):
        self.device = device
        src = np.load(HOME / "dictionary.npz")
        self.items = src["items"]
        self.ink = src["ink"]
        with np.load(idx) as f:
            if hash_of(model / "model.safetensors") != str(f["model"]) or hash_of(
                HOME / "dictionary.npz"
            ) != str(f["dictionary"]):
                raise ValueError("stale feature index")
            self.bank = torch.as_tensor(f["bank"], device=device)
        assert self.bank.size(0) == len(self.items) == len(self.ink)
        self.reader = restore(model, device)
        self.cosine = None
        self.binary = None
        self.mass = None

    def labels(self):
        source = HOME / "source/index.jsonl"
        root = [json.loads(s)[0] for s in source.read_text().splitlines()]
        return [root[i] for i in self.items[:, 0]]

    def dense(self, func):
        values = []
        for k in range(0, len(self.ink), 1536):
            values.append(
                func(torch.as_tensor(self.ink[k : k + 1536], device=self.device))
            )
            pace(self.device)
        return torch.cat(values)

    @torch.no_grad()
    def ranks(self, x, methods=METHODS, limit=48, batch=80):
        methods = set(methods)
        if not methods or methods - set(METHODS):
            raise ValueError("unknown retrieval method")
        if self.cosine is None and methods & {"soft", "blend"}:
            self.cosine = self.dense(soft)
        if self.binary is None and "overlap" in methods:
            self.binary = self.dense(lambda a: (a.flatten(1) >= 128).float())
            self.mass = self.binary.sum(1)
        result = {m: [] for m in sorted(methods)}
        for j in range(0, len(x), batch):
            image = torch.as_tensor(x[j : j + batch], device=self.device)

            def keep(k, s):
                if k in methods:
                    v, i = s.topk(limit, dim=1)
                    result[k].append((i.cpu().numpy(), v.cpu().numpy()))
                    pace(self.device)

            if methods & {"soft", "blend"}:
                cos = soft(image) @ self.cosine.T
                keep("soft", cos)
            if methods & {"learned", "blend"}:
                emb = self.reader(image.float() / 255) @ self.bank.T
                keep("learned", emb)
            if "blend" in methods:
                keep("blend", 0.70 * emb + 0.30 * cos)
            if "overlap" in methods:
                bw = (image.flatten(1) >= 128).float()
                inter = bw @ self.binary.T
                keep(
                    "overlap",
                    inter / (bw.sum(1, keepdim=True) + self.mass - inter).clamp(min=1),
                )
        return {
            m: tuple(np.vstack(v) for v in zip(*out, strict=True))
            for m, out in result.items()
        }


def unique_labels(ids, lib, k):
    # Keep the first ranked variant for each character.
    output = []
    for row in lib.items[ids, 1]:
        entries = list(dict.fromkeys(row))[:k]
        output.append(entries + [-1] * (k - len(entries)))
    return np.array(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, default=HOME / "model")
    p.add_argument("--device", default="cuda")
    p.add_argument("--output", type=Path, default=HOME / "index.npz")
    a = p.parse_args()
    index(a.model, a.device, a.output)
