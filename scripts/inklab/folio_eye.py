"""Independent local-style feature net. Only sees real training books.

Within a batch, each transcription is shown across several different
books. The head is trained to retrieve the book, not to transcribe the
character. Sum moments over positions and evaluate on unseen books using
distances, not the learned classification head. Also test binary masks,
whose paper, ink levels and edge pixels have been discarded.
"""

import argparse
import copy
import json
from pathlib import Path
import time
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from archive import ROOT
from blocks import Local, ema_update, load_weights, pack, save_weights, seed_all
from cool import pace
from folio_data import load, read, training_set


class Measure(nn.Module):
    def __init__(self, d, books):
        super().__init__()
        self.small = nn.Sequential(
            nn.Linear(16, d), nn.GELU(), Local(d, d), nn.LayerNorm(d), nn.GELU()
        )
        self.medium = nn.Sequential(
            nn.Linear(d * 4, d * 2), nn.GELU(), Local(d * 2, d * 2), nn.LayerNorm(d * 2), nn.GELU()
        )
        self.large = nn.Sequential(
            nn.Linear(8 * d, 3 * d), nn.GELU(), Local(d * 3, d * 3), nn.GELU()
        )
        self.vec = nn.Sequential(
            nn.Linear(d * 12, d * 4), nn.LayerNorm(d * 4), nn.SiLU(), nn.Linear(d * 4, d * 3)
        )
        self.head = nn.Linear(d * 3, books, bias=False)

    def forward(self, x, feature=False):
        a = self.small(pack((x - 0.16)[..., None] * 3.0, 4))
        b = self.medium(pack(a))
        c = self.large(pack(b))
        parts = []
        for h in (a, b, c):
            avg = h.mean((1, 2))
            std = (h.square().mean((1, 2)) - avg.square()).clamp(min=0.0001).sqrt()
            parts.extend((avg, std))
        code = F.normalize(self.vec(torch.cat(parts, 1)), dim=-1)
        if feature:
            return code
        return F.linear(code, F.normalize(self.head.weight, dim=-1)) * 19.0


@torch.inference_mode()
def describe(net, images, binary=False):
    device = next(net.parameters()).device
    out = []
    for i in range(0, len(images), 96):
        z = torch.as_tensor(images[i : i + 96], device=device)
        z = z.float() / 255.0 if not binary else (z >= 128).float()
        out.append(net(z, True).detach().cpu().numpy())
        pace(device)
    return np.concatenate(out)


def read_eye(root, device="cpu"):
    target = root / "folio-eye"
    cfg = read(target / "config.json")
    return load_weights(Measure(cfg["d"], len(cfg["books"])), target / "model.safetensors", device)


def validation(net, panel):
    # Two repetitions of the same 20 kana from each of the 7 books.
    ink = panel["ink"][(panel["kind"] == 0) & (panel["rep"] < 4)]
    assert len(ink) == 7 * 20 * 4
    numbers = []
    for binary in (False, True):
        obs = describe(net, ink, binary).reshape(7, 20, 4, -1)
        # Alternate which kana form the lookup set to avoid matching a
        # visual neighbour to another instance of the same character.
        a, b = obs[:, ::2].mean(1), obs[:, 1::2].mean(1)
        delta = ((a[:, None, :, None, :] - b[None, :, None, :, :]) ** 2).sum(-1)
        ids = np.eye(7, dtype=bool)
        correct = delta[ids].mean()
        other = delta[~ids].mean()
        row = (delta.argmin(1) == np.arange(7)[:, None, None]).mean()
        col = (delta.argmin(0) == np.arange(7)[:, None, None]).mean()
        numbers.extend([round(float((row + col) * 0.5), 5), round(float(1 - correct / other), 5)])
    return numbers


def design(data, books, seed, steps, batch):
    # Five books per transcription. Exclude book-unique characters. Given
    # a character, sample eligible books uniformly then a single crop.
    r = np.random.default_rng(seed)
    index = data["y"][:, 0] * 64 + data["b"]
    assert max(books) < 64
    count = np.bincount(index, minlength=64 * (len(data["classes"]) + 1))
    off = np.cumsum(count) - count
    rows = np.argsort(index, kind="stable")
    eligible = count.reshape(-1, 64)[:, books] >= 2
    options = eligible.sum(1)
    prob = np.where(options >= 5, options.astype(float) ** 1.65, 0.0)
    assert batch % 5 == 0
    total = batch * steps // 5
    chars = r.choice(len(prob), total, p=prob / prob.sum())
    order = (r.random((total, len(books))) - 2.0 * eligible[chars]).argsort(1)[:, :5]
    choice = (chars[:, None] * 64 + books[order]).ravel()
    take = off[choice] + (r.random(len(choice)) * count[choice]).astype(int)
    return rows[take].reshape(steps, batch).copy()


def train(a):
    seed_all(a.seed)
    dst = a.out or a.root / "folio-eye"
    dst.mkdir(exist_ok=True, parents=True)
    data = training_set(a.root)
    panel, meta = load(a.root, "val", True)
    books, ids = np.unique(data["b"], return_inverse=True)
    chosen = design(data, books, a.seed + 42, a.steps, a.batch)
    cfg = dict(
        d=a.d,
        batch=a.batch,
        books=[data["books"][i - 1] for i in books],
        seed=a.seed,
        steps=a.steps,
        lr=a.lr,
        train=data["key"],
        check=a.check,
        val=meta["hashes"],
    )
    assert set(meta["books"]).isdisjoint(cfg["books"])
    net = Measure(a.d, len(books)).to(a.device)
    ema = copy.deepcopy(net).requires_grad_(False).eval()
    opt = torch.optim.AdamW(
        net.parameters(), lr=a.lr, betas=(0.9, 0.975), weight_decay=0.04, foreach=True
    )
    x = torch.from_numpy(data.pop("x")).to(a.device)
    b = torch.from_numpy(ids).long().to(a.device)
    pos = torch.from_numpy(chosen).to(a.device)
    start = time.monotonic()
    best = -float("inf")
    log = []
    print(len(x), len(books), "parameters", sum(p.numel() for p in net.parameters()), flush=True)
    for i in range(1, a.steps + 1):
        idx = pos[i - 1]
        g = x[idx].float() / 255
        # Shared binary or continuous input type per character across the five books.
        flags = torch.rand((a.batch // 5, 1, 1, 2), device=a.device).repeat_interleave(5, 0)
        binary = flags[..., 0] < 0.49
        view = torch.where(binary, (g > (0.42 + 0.16 * flags[..., 1])).float(), g)
        shift = (int((i * 31) % 5) - 2, int((i * 7 // 5) % 5) - 2)
        view = torch.roll(view, shift, (1, 2))
        logits = net(view)
        loss = F.cross_entropy(logits, b[idx], label_smoothing=0.025)
        for group in opt.param_groups:
            group["lr"] = float(
                a.lr * min(1.0, i / 210.0) * (0.16 + 0.84 * np.cos(np.pi * 0.5 * i / a.steps) ** 2)
            )
        opt.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(net.parameters(), 2.0)
        opt.step()
        ema_update(ema, net, min(0.994, 1 - 6 / (i + 6)))
        pace(a.device)
        if i == 1 or i % 200 == 0:
            print(i, round(loss.item(), 5), round(time.monotonic() - start, 1), flush=True)
        if i % a.check == 0 or i == a.steps:
            stats = validation(ema, panel)
            score = stats[1] + stats[3] + 0.25 * (stats[0] + stats[2])
            print("validation", i, stats, flush=True)
            log.append(dict(step=i, accuracy=stats[::2], separation=stats[1::2]))
            if score > best:
                best = score
                save_weights(ema, dst)
                (dst / "config.json").write_text(
                    json.dumps(dict(cfg, selected=i, score=score), indent=1) + "\n"
                )
            (dst / "history.json").write_text(json.dumps(log, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    p.add_argument("--seed", type=int, default=1036885)
    p.add_argument("--d", type=int, default=32)
    p.add_argument("--batch", type=int, default=70)
    p.add_argument("--steps", type=int, default=11200)
    p.add_argument("--lr", type=float, default=0.0012)
    p.add_argument("--check", type=int, default=800)
    train(p.parse_args())
