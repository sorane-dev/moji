"""Prefer distinguishable allographs before any letter is synthesized.

Estimate a letter-specific distribution of evidence from training examples.
Subtract each query from its own cluster before comparing its coarse ink
with the prototypes of other letters. No reader or held-out page is used.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from column_bank import load
from columns import open_split
from modes import shrink
from sources import ROOT, hash_of

# Preference in log probability units, global temperature multiplier,
# soften the commitment to the letter shape at internal boundaries.
CHOICES = {
    "clear": (1.16, 1.0, False),
    "distinct": (2.18, 1.0, False),
    "common": (0.0, 0.67, False),
    "soft": (1.16, 1.0, True),
    "lucid": (2.18, 1.0, True),
    "calm": (2.18, 1.0, True),
}

# Alternative times to release the allograph chart. Geometry and style
# decisions are exactly those of 'lucid', with the very same noise.
RELEASE = {
    "nochart": (0.0, 0.1, 0.0),
    "sooner": (0.12, 0.45, 1.0),
    "early": (0.34, 0.70, 1.0),
    "brisk": (0.34, 0.70, 2.0),
    "linger": (0.62, 0.90, 1.0),
    "snap": (0.78, 0.97, 1.0),
    "even": (0.23, 0.58, 1.0),
    "middle": (0.27, 0.61, 1.25, 0.22, 0.0),
    "brush": (0.40, 0.72, 1.3, 0.16, 1.0),
    "close": (0.56, 0.83, 1.15, 0.0, 1.0),
    "retrace": (0.78, 0.95, 1.0, 0.0, 1.0),
    "wash": (0.19, 0.49, 1.8, 0.13, 0.7),
}
# Chosen on the 192-line validation panel before running held-out books.
WINDOW = {"calm": RELEASE["brush"]}


def features(a):
    x = a.reshape(len(a), 16, 16)
    # Neighboring tiles may have intruded into the edges. Discount those.
    taper = torch.tensor([0.24, 0.48, 0.78] + [1.0] * 10 + [0.78, 0.48, 0.24], device=a.device)
    w = taper[:, None] * (0.82 + 0.18 * taper[None, :])
    u = (x * w).flatten(1)
    return u / (u.square().sum(1, keepdim=True) + 2.0).sqrt()


def train(root):
    start = monotonic()
    book = root / "column-bank"
    tags = load(root, "train")
    pos = tags["tags"][:, 1]
    y = tags["y"]
    with np.load(book / "bank.npz") as f:
        means = f["avg"]
        count = f["count"]
    row, slot = np.nonzero(count)
    x = shrink(open_split(root, "train")["x"])
    assert np.array_equal(np.bincount(y), count.sum(1))
    total = np.load(book / "total.npy")
    assert (
        np.max(np.abs(total - count[:, :, None, None] * means) / count[:, :, None, None].clip(1))
        < 1.0e-5
    )
    refs = features(torch.as_tensor(means[row, slot]))
    symbols = torch.as_tensor(row)
    scores = []
    margin = []
    for lo in range(0, len(x), 512):
        sl = slice(lo, lo + 512)
        query = torch.from_numpy(x[sl])
        letter = y[sl]
        curr = (letter, pos[sl])
        peer = torch.from_numpy(
            ((total[curr] - x[sl]) / np.maximum(count[curr][:, None, None] - 1, 1)).astype(
                "float32"
            )
        )
        f = features(query)
        own = (f * features(peer)).sum(1)
        values = f @ refs.T
        alt = values.masked_fill(symbols[None] == torch.as_tensor(letter)[:, None], -2.0).amax(1)
        m = own - alt
        scores.append(torch.sigmoid((m - 0.012) * 26.0).numpy())
        margin.append(m.numpy())
        if lo % 32768 == 0:
            print(lo, len(x), round(monotonic() - start, 1), flush=True)

    def aggregate(v):
        result = np.zeros_like(count, dtype="float32")
        np.add.at(result, (y, pos), np.concatenate(v))
        return result

    raw = aggregate(scores)
    # Shrink low counts toward a character's own frequency-weighted mean.
    center = (raw.sum(1) + 1.0) / (count.sum(1) + 2.0)
    avg = (raw + 12 * center[:, None]) / (count + 12.0)
    adjusted = (avg - center[:, None]) / 0.102
    adjusted = np.where(count > 1, adjusted, 0.0).clip(-2.0, 2.0).astype("float32")
    path = root / "column-clarity"
    path.mkdir(exist_ok=True)
    np.savez(
        path / "estimates.npz",
        score=adjusted,
        margin=aggregate(margin) / np.maximum(1, count),
        counts=count,
        probability=avg.astype("float32"),
    )
    cfg = dict(
        bank=json.loads((book / "config.json").read_text())["bank"],
        source=hash_of(path / "estimates.npz"),
        examples=len(y),
        clusters=len(row),
        smoothing=12,
        scale=0.102,
    )
    (path / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    print(
        "scores",
        np.quantile(adjusted[row, slot], [0, 0.05, 0.25, 0.5, 0.75, 0.95, 1]),
        "time",
        round(monotonic() - start, 2),
        flush=True,
    )


def table(root, device="cpu"):
    path = root / "column-clarity"
    cfg = json.loads((path / "config.json").read_text())
    if cfg["bank"] != json.loads((root / "column-bank/config.json").read_text())["bank"] or cfg[
        "source"
    ] != hash_of(path / "estimates.npz"):
        raise ValueError("字形の識別度と字形辞書の版が異なります")
    with np.load(path / "estimates.npz") as z:
        return torch.tensor(z["score"], device=device), cfg["source"]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    a = p.parse_args()
    train(a.root)
