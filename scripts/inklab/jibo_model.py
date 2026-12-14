"""Logically separate readings, code points, recurring shapes and ink."""

from pathlib import Path
from dataclasses import dataclass

import numpy as np
import torch
from torch import nn

from blocks import load_weights
from jibo_bank import Forms
from jibo_data import read
from kuzu import Scribe, load_scribe, sample
from sources import hash_of


class Spelling(nn.Module):
    def __init__(self, sounds, books, d, variants):
        super().__init__()
        self.flow = Scribe(sounds, books, d, planned=True)
        self.variant = nn.Embedding(variants + 1, d * 4, padding_idx=0)
        nn.init.normal_(self.variant.weight[1:], std=0.085)

    def code(self, labels, v):
        return self.flow.code(labels) + self.variant(v)


def restore(root, folder=None, device="cpu"):
    base = Path(folder or root / "jibo-model")
    cfg = read(base / "config.json")
    if hash_of(root / "jibo/bank.npz") != cfg["bank"]:
        raise ValueError("trained with different layouts")
    return load_weights(Spelling(**cfg["network"]), base / "model.safetensors", device)


@dataclass(frozen=True)
class Method:
    trained: bool
    layout: str
    tag: bool = False


METHODS = {
    "plain": Method(False, "prior"),
    "retag": Method(False, "lookup"),
    "prefer": Method(False, "prefer"),
    "regroup": Method(False, "pure"),
    "average": Method(False, "mean"),
    "token": Method(True, "blank", True),
    "without": Method(True, "pure", False),
    "full": Method(True, "pure", True),
    "token_old": Method(True, "lookup", True),
    "token_mean": Method(True, "mean", True),
}


class Set:
    def __init__(self, root, device="cpu", model=None):
        self.root = root
        self.device = device
        self.model = model
        self.forms = Forms(root)
        self.known = None
        self.trained = None

    def required(self, key):
        spec = METHODS[key]
        if spec.trained:
            if self.trained is None:
                self.trained = restore(self.root, self.model, self.device)
            return self.trained.flow
        if self.known is None:
            self.known = load_scribe(self.root / "modes", self.device)[0]
        return self.known

    @torch.inference_mode()
    def generate(
        self,
        key,
        v,
        seeds,
        guide=1.65,
        steps=18,
        batch=64,
        book=0,
        choices=None,
        consistency=0.0,
        book_code=None,
    ):
        spec = METHODS[key]
        k = spec.layout
        v = np.asarray(v)
        seeds = np.asarray(seeds)
        n = len(v)
        if (v <= 0).any() or len(seeds) != n:
            raise ValueError("need a variant and a seed for each drawing")
        y = self.forms.sound[v]
        if k == "blank":
            idx = loc = np.full(n, -1, dtype="int32")
        else:
            idx, loc = self.forms.choose(k, v, seeds, book, choices)
        net = self.required(key)
        # Identical input to the prior condition should give identical
        # output regardless of the requested variant.
        which = v if spec.tag else np.zeros_like(y)
        keyvec = np.stack([which, y, seeds, idx], 1)
        _, selected, inv = np.unique(keyvec, axis=0, return_index=True, return_inverse=True)
        frames = []
        for j in range(0, len(selected), batch):
            part = selected[j : j + batch]
            labels = torch.as_tensor(y[part, None], device=self.device)
            books = torch.full((len(part),), book, device=self.device, dtype=torch.long)
            code = None
            if spec.tag:
                var = torch.as_tensor(v[part, None], device=self.device)
                code = self.trained.code(labels, var)
            if book_code is not None:
                if book != 0:
                    raise ValueError("choose either a known book or an inferred token")
                if code is None:
                    code = net.code(labels)
                z = torch.as_tensor(book_code, dtype=code.dtype, device=self.device).reshape(
                    1, 1, -1
                )
                code = code + (0.23 / 0.60) * z
            layout = (
                np.zeros((len(part), 16, 16), "float32")
                if k == "blank"
                else self.forms.plates(k)[idx[part]]
            )
            result = sample(
                net,
                labels,
                books,
                seeds[part],
                steps,
                guide,
                charts=layout,
                embedding=code,
                consistency=consistency,
            )
            frames.append(np.rint(result * 255).astype("uint8"))
        ink = np.concatenate(frames)[inv.reshape(-1)]
        return dict(ink=ink, global_mode=idx, mode=loc)
