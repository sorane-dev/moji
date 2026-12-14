"""Learn to recover superposed ink without hand-partitioned fonts.

Training and model selection use only the two completed Noto training
banks. Recombine whole glyphs or hypothesized parts at random spacings,
including physically overlapping positions. Synthetic validation uses
whole impressions to avoid mistaking proxy partitions for truth.
"""

import argparse
from pathlib import Path
import copy
import json
import math
from time import monotonic

import numpy as np
import torch

from blocks import ema_update, seed_all, save_weights
from cool import pace
from peel import Peel, data_files, lattice, loss, mapped
from pieces_data import STYLES
from sources import ROOT


class Samples:
    def __init__(self, root, device):
        self.device = device
        arrays = {}
        sources = []
        for style in STYLES:
            raw, table, cfg = data_files(root, style, True)
            sources.append(cfg)
            for k in ("refs", "boxes", "prior", "turns", "whole", "parts"):
                arrays.setdefault(k, []).append(raw if k == "parts" else table[k])
        self.t = {k: torch.from_numpy(np.concatenate(v)).to(device) for k, v in arrays.items()}
        self.xy = lattice(128).to(device)
        n = len(raw)
        assert len(self.t["parts"]) == 2 * n
        fixed = np.random.default_rng(50389).permutation(n)

        # This is a check *within* the training dictionary. It is not a
        # new glyph test. Peer means remain those of the training corpus.
        def duplicate(v):
            return torch.as_tensor(np.r_[v, v + n], device=device)

        self.valid = duplicate(fixed[:1024])
        self.teach = duplicate(fixed[1024:])
        self.source = sources
        self.n = n
        self.side = torch.arange(2, device=device)
        self.flip = torch.tensor([1.0, -1.0], device=device)
        self.spacing = torch.tensor(
            [[6.0, 7.0, 58.0, 119.0], [56.0, 6.0, 122.0, 122.0]], device=device
        )
        self.clip_min = torch.tensor([1.0, 1.0, 18.0, 32.0], device=device)
        self.clip_max = torch.tensor([107.0, 86.0, 127.0, 127.0], device=device)

    def choose(self, n, gen=None):
        table = self.t

        def noise(*shape):
            return torch.rand(n, *shape, generator=gen, device=self.device)

        def centered(s, *shape):
            return (noise(*shape) - 0.5) * 2 * s

        valid = gen is not None
        pool = self.valid if valid else self.teach
        first, second = pool[torch.randint(len(pool), (2, n), device=self.device, generator=gen)]
        # Real cut, shuffled halves, or independent full glyphs.
        if valid:
            repeat = torch.zeros(n, dtype=torch.bool, device=self.device)
            full = torch.ones((n, 2), dtype=torch.bool, device=self.device)
        else:
            repeat = noise() < 0.54
            full = (noise(2) < 0.68) & ~repeat[:, None]
        j = torch.stack([first, torch.where(repeat, first, second)], 1)
        src = table["parts"][j]
        layer = src[:, self.side, self.side]
        plain = src[:, :, 0] + src[:, :, 1]
        src = torch.where(full[:, :, None, None], plain, layer).float() / 255.0
        boxes = table["boxes"][j]
        origin = torch.where(full[:, :, None], boxes[:, :, 2], boxes[:, self.side, self.side])
        refs = table["refs"][j, self.side]
        whole = table["whole"][j]
        refs = refs.masked_fill(full[:, :, None, None, None], 0)
        refs[:, :, 3] = torch.where(full[:, :, None, None], whole, refs[:, :, 3])
        hint = table["prior"][j, self.side]
        hint = torch.where(full[:, :, None], self.spacing, hint)
        # Perturb or remove entire sources of evidence. Never reveal the
        # exact location and scale of a fabricated overlap in the guide.
        refs = refs * ((noise(2, 4, 1, 1) > 0.16) & (noise(1, 1, 1, 1) > 0.075))
        hint = hint + centered(2.1, 2, 4)
        channel = table["turns"][first]

        # Fit each side to an independently changed interval, then close
        # or open the gap. The y axis is deliberately less malleable.
        affine = origin.clone()
        affine[:, :, 1::2] += centered(2.0, 2, 1) + centered(1.4, 2, 2)
        if valid:
            gap = centered(13.0) + 8.0
        else:
            gap = centered(12.0) + 6.5
        center = 0.5 * (origin[:, 0, 2] + origin[:, 1, 0]) + centered(3.0)
        center = torch.where(full.any(1), 62.0 + centered(17.0), center).clamp(14.0, 113.0)
        raw = origin[:, 0, 2] - origin[:, 1, 0]
        if not valid:
            gap = torch.where(repeat & (noise() < 0.44), raw + centered(4.0), gap)
        affine[:, 0, 2] = center + 0.5 * gap
        affine[:, 1, 0] = center - 0.5 * gap
        affine[:, :, 0::2] += centered(1.8, 2, 1)
        dest = torch.maximum(self.clip_min, torch.minimum(self.clip_max, affine))
        dest[:, :, 2:] = torch.maximum(dest[:, :, 2:], dest[:, :, :2] + 3.0)
        if not valid:
            keep = repeat & (noise() < 0.22)
            dest = torch.where(keep[:, None, None], origin, dest)
        scale = (origin[:, :, 2:] - origin[:, :, :2]) / (dest[:, :, 2:] - dest[:, :, :2]).clamp(
            min=1.0
        )
        shift = origin[:, :, :2] - scale * dest[:, :, :2]
        g = (self.xy * scale[:, :, None, None] + shift[:, :, None, None]) / 64.0 - 1.0
        alpha = mapped(src.reshape(2 * n, 1, 128, 128), g.flatten(0, 1)).view(n, 2, 128, 128)
        return (alpha.amax(1), refs, hint, channel), alpha


@torch.inference_mode()
def validate(model, data, batch, device):
    gen = torch.Generator(device=device).manual_seed(34158)
    scores = []
    counts = []
    for _ in range(16):
        x, a = data.choose(batch, gen)
        pred = model(*x)
        score = loss(pred, a)
        truth = a >= 0.5
        idx = pred.argmax(-1)
        given = truth.any(1)
        layer = torch.stack([(idx != 1) & given, (idx != 0) & given], 1)
        overlap = (layer & truth).sum((2, 3)).float() / (layer | truth).sum((2, 3)).clamp_min(1)
        joint = (idx == 2) & given
        shared = truth.all(1)
        scores.append(
            torch.stack([score, overlap.mean(), (overlap.amin(1) >= 0.95).float().mean()])
        )
        counts.append(torch.stack([(joint & shared).sum(), joint.sum(), shared.sum()]))
        pace(device)
    ce, iou, good = torch.stack(scores).mean(0).tolist()
    tp, p, t = torch.stack(counts).sum(0).tolist()
    return dict(
        loss=ce,
        miou=iou,
        both95=good,
        shared_precision=tp / max(1, p),
        shared_recall=tp / max(1, t),
        shared_f1=2 * tp / max(1, p + t),
    )


def train(root, device, d, batch, steps, check, seed, out, lr):
    seed_all(seed)
    folder = out or root / "peel"
    folder.mkdir(exist_ok=True, parents=True)
    data = Samples(root, device)
    model = Peel(d).to(device)
    ema = copy.deepcopy(model).requires_grad_(False).eval()
    print(len(data.teach), sum(p.numel() for p in model.parameters()), flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, betas=(0.9, 0.985), weight_decay=0.012)
    start = monotonic()
    best = -10.0
    running = []
    history = []
    for i in range(1, steps + 1):
        x, a = data.choose(batch)
        train_loss = loss(model(*x), a)
        rate = lr * min(1.0, i / 360) * (0.09 + 0.91 * math.cos(i / steps * math.pi * 0.5) ** 2)
        for group in opt.param_groups:
            group["lr"] = rate
        opt.zero_grad(set_to_none=True)
        train_loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 0.8)
        opt.step()
        ema_update(ema, model, min(0.994, i / (i + 1)))
        pace(device)
        running.append(float(train_loss.detach()))
        if i % 120 == 0 or i in (1, steps):
            print(
                i,
                "loss",
                round(float(np.mean(running)), 7),
                "elapsed",
                round(monotonic() - start, 1),
                flush=True,
            )
            running = []
        if i % check == 0 or i == steps:
            stats = validate(ema, data, batch, device)
            value = stats["miou"] + 0.07 * stats["shared_f1"] + 0.05 * stats["both95"]
            print("validation", i, {k: round(v, 5) for k, v in stats.items()}, flush=True)
            history.append(dict(step=i, **stats))
            (folder / "history.json").write_text(json.dumps(history, indent=1) + "\n")
            if value > best:
                best = value
                save_weights(ema, folder)
                cfg = dict(
                    d=d,
                    batch=batch,
                    seed=seed,
                    steps=steps,
                    check=check,
                    lr=lr,
                    selected=i,
                    criterion=value,
                    synthetic=stats,
                    sources=data.source,
                )
                (folder / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--seed", type=int, default=543811)
    ap.add_argument("--d", type=int, default=40)
    ap.add_argument("--lr", type=float, default=0.00074)
    ap.add_argument("--steps", type=int, default=19200)
    ap.add_argument("--batch", type=int, default=24)
    ap.add_argument("--check", type=int, default=600)
    train(**vars(ap.parse_args()))
