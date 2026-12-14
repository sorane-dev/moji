"""Distribution over boundary curves given two allographs and their rhythm."""

import json
import numpy as np
import torch
from torch import nn

from blocks import load_weights
from column_stitches import K, merge
from sources import hash_of

METHODS = ("border", "stroke", "faint")


class Motif(nn.Module):
    def __init__(self, vocab):
        super().__init__()
        self.label = nn.Embedding(vocab, 18)
        self.q = nn.Sequential(nn.Linear(256, 128), nn.SiLU(), nn.Dropout(0.09), nn.Linear(128, 80))
        self.read = nn.Sequential(
            nn.Linear(80 + 36 + 6, 158),
            nn.SiLU(),
            nn.Dropout(0.18),
            nn.Linear(158, 128),
            nn.SiLU(),
            nn.Linear(128, 2 * K),
        )

    def forward(self, y, tags, charts):
        # Training-only mean images for these two form codes. Use only
        # the part of each image which touches this boundary.
        bands = torch.cat([charts[:, 0, -8:], charts[:, 1, :8]], 1).flatten(1)
        p = self.q(bands * 3.0)
        words = self.label(y).flatten(1)
        meter = tags[:, :, 2:].float() / 4.0 - 1.5
        link = tags[:, 0, 0]
        extra = torch.stack([link.float(), torch.where(link > 0, 1.0, -1.0)], 1)
        out = self.read(torch.cat([p, words, meter.flatten(1), extra], 1))
        return out.view(-1, 2, K)[torch.arange(len(out), device=out.device), link]


class Stitch:
    def __init__(self, root):
        d = root / "column-stitches"
        plan = json.loads((d / "config.json").read_text())
        cfg = json.loads((d / "model.json").read_text())
        if (
            plan["bank"] != json.loads((root / "column-bank/config.json").read_text())["bank"]
            or cfg["source"] != hash_of(d / "config.json")
            or plan["version"] != hash_of(d / "vocab.npz")
        ):
            raise ValueError("letter and boundary vocabularies do not match")
        self.net = load_weights(Motif(cfg["vocab"]), d / "model.safetensors", "cpu")
        with np.load(d / "vocab.npz") as f:
            self.centers = f["centers"]
        self.hash = hash_of(d / "model.safetensors")

    @torch.inference_mode()
    def guide(self, y, tags, charts, seeds, method):
        if method not in METHODS:
            raise ValueError("unknown seam strategy")
        if method == "faint":
            return charts
        n, k = y.shape
        pairs = np.arange(k - 1)[:, None] + np.arange(2)
        fields = torch.as_tensor(charts.reshape(n, k, 16, 16)[:, pairs].reshape(-1, 2, 16, 16))
        codes = torch.as_tensor(y[:, pairs].reshape(-1, 2), dtype=torch.long)
        settings = torch.as_tensor(tags[:, pairs].reshape(-1, 2, 4), dtype=torch.long)
        links = settings[:, 0, 0].numpy()
        if (links < 0).any():
            raise ValueError("missing boundary type")
        prob = self.net(codes, settings, fields).softmax(-1).numpy()
        if method == "border":
            data = np.einsum("bk,bkij->bij", prob, self.centers[links])
        elif method == "stroke":
            # Independent PRNG stream. Changing a boundary choice need not
            # change the image noise or the planned per-character variables.
            u = np.concatenate(
                [np.random.default_rng(int(seed) + 103894).random(k - 1) for seed in seeds]
            )
            take = (prob.cumsum(1) < u[:, None]).sum(1).clip(0, K - 1)
            data = self.centers[links, take]
        return merge(charts, data.reshape(n, k - 1, 8, 16))
