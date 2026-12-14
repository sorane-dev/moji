"""Two independent uses for a reference: choose an ink layout, condition
the brush decoder. Neither receives target-letter examples from the book.
"""

from dataclasses import dataclass
import math
from time import monotonic
import numpy as np
import torch

from cool import pace
from folio_style import Space
from kuzu import BIAS, SIGMA, load_scribe, sample
from modes import Bank, shrink


class Layout:
    def __init__(self, root, space):
        self.bank = Bank(root / "modes")
        self.books = space.books
        self.pos = {c: np.flatnonzero(self.bank.cls == c) for c in np.unique(self.bank.cls)}
        self.tables = {}
        for k, i in self.pos.items():
            freq = self.bank.freq[i]
            total = freq / freq.sum()
            f = self.bank.books[i][:, self.books].T
            empirical = (f + 8.0 * total) / (f.sum(1, keepdims=True) + 8.0)
            self.tables[k] = total, empirical

    def select(self, labels, seeds, weights=None, ratio=1.0):
        # Common Gumbel variates for the same letter, repetition and book
        # contrast, coupling the prior and the adapted draws.
        chosen = []
        for j, (c, seed) in enumerate(zip(labels, seeds, strict=True)):
            p, table = self.tables[c]
            if weights is not None:
                p = (1.0 - ratio) * p + ratio * (weights[j] @ table)
            idx = self.pos[c]
            g = np.random.default_rng(int(seed) + 886187).gumbel(size=len(p))
            chosen.append(idx[np.argmax(g + np.log(p.clip(min=1e-12)))])
        return np.asarray(chosen)

    def nearest(self, images, labels):
        # Matches used only on supports (latent inversion) or *after*
        # generation to audit variants. Normalize area as at clustering.
        small = shrink(images)
        idx = []
        for ch, v in zip(labels, small, strict=True):
            where = self.pos[ch]
            z = self.bank.avg[where]
            dif = z / np.linalg.norm(z, axis=(1, 2), keepdims=True).clip(min=0.01) - v / max(
                0.01, np.linalg.norm(v)
            )
            idx.append(where[np.argmin(np.sum(dif**2, (1, 2)))])
        return np.array(idx)

    def log_score(self, y, nearest, weights):
        control = []
        score = []
        for k, t, b in zip(y, nearest, weights, strict=True):
            pos = int(np.flatnonzero(self.pos[k] == t)[0])
            p, q = self.tables[k]
            control.append(p[pos])
            score.append(b @ q[:, pos])
        return np.log2(np.array(score) / np.array(control))


def embedding(net, y, offset):
    # The null book vector is added by Scribe.forward. This correction
    # recovers the same conditional token as the weighted book vector.
    return net.code(y) + (0.23 / 0.60) * offset[:, None, :]


def optimize(
    net, planner, initial, pictures, labels, steps=144, lr=0.092, prior=0.0065, seed=374202
):
    """Adapt a *single* volume token from the score of 16 other letters."""
    dev = next(net.parameters()).device
    generator = torch.Generator(device=dev).manual_seed(seed)
    n, m = pictures.shape[:2]
    y = np.broadcast_to(labels, (n, m)).copy()
    net.requires_grad_(False)
    idx = planner.nearest(pictures.reshape(-1, 64, 64), y.ravel())
    chart = torch.as_tensor(planner.bank.avg[idx], device=dev)
    target = torch.as_tensor(pictures.reshape(-1, 64, 64), device=dev)
    v = (target.float() / 255.0 - BIAS) / SIGMA
    y = torch.tensor(y.ravel()[:, None], device=dev)
    b = torch.zeros(n * m, dtype=torch.long, device=dev)
    x0 = initial.detach().clone()
    code = x0.clone().requires_grad_(True)
    opt = torch.optim.Adam([code], lr=lr, betas=(0.88, 0.96))
    losses = []
    for i in range(steps):
        # Mid-trajectory denoising contains information about both the
        # stroke and the amount of ink. Keep some high noise examples.
        def uniform(*shape):
            return torch.rand(shape, generator=generator, device=dev)

        t = ((torch.arange(m, device=dev) + uniform(n, m)) / m + i * 0.38197).remainder(1).flatten()
        t = 0.1 + 0.83 * t
        sin = (t * (math.pi * 0.5)).sin()[:, None, None]
        cos = (t * (math.pi * 0.5)).cos()[:, None, None]
        z = torch.randn(v.shape, generator=generator, device=dev)
        true = cos * v - sin * z
        h = embedding(net, y, code.repeat_interleave(m, dim=0))
        chart_drop = chart * (uniform(n * m, 1, 1) < 0.8)
        pred = net(cos * z + sin * v, t, y, b, chart_drop, h)
        score = (pred - true).square().mean()
        loss = score + prior * (code - x0).square().mean()
        opt.param_groups[0]["lr"] = lr * (0.3 + 0.7 * math.cos(0.5 * math.pi * i / steps) ** 2)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        pace(dev)
        if i in (0, steps // 2, steps - 1):
            losses.append(
                [i + 1, float(score.detach()), float((code - x0).square().mean().detach())]
            )
    return code.detach(), losses


@dataclass
class Cue:
    weight: np.ndarray
    delta: np.ndarray
    obs: np.ndarray
    residual: np.ndarray
    axes: np.ndarray


class Brush:
    def __init__(self, root, device="cpu"):
        self.space = Space(root)
        self.layout = Layout(root, self.space)
        self.net, self.cfg = load_scribe(root / "modes", device)
        self.device = device
        table = self.net.book.weight.detach().cpu().numpy()
        self.dictionary = table[self.space.books] - table[0:1]

    def reference(self, ink, labels, temperature=2.0):
        from folio_style import measure

        feat = measure(ink)
        style = self.space.encode(feat, labels)
        p = self.space.probabilities(style, temperature)
        return Cue(
            p, p.astype("float32") @ self.dictionary, feat, self.space.standard(feat, labels), style
        )

    def invert(self, cue, x, labels, steps):
        t = monotonic()
        z, losses = optimize(
            self.net, self.layout, torch.as_tensor(cue.delta, device=self.device), x, labels, steps
        )
        print("fit codes", steps, losses, round(monotonic() - t, 2), flush=True)
        return z.cpu().numpy()

    @torch.inference_mode()
    def predict(self, net, labels, seeds, modes, delta, steps, guide, batch=48, consistency=0.0):
        out = []
        for start in range(0, len(labels), batch):
            sel = slice(start, start + batch)
            y = torch.as_tensor(labels[sel, None], dtype=torch.long, device=self.device)
            off = torch.as_tensor(delta[sel], dtype=torch.float32, device=self.device)
            h = embedding(net, y, off)
            charts = self.layout.bank.avg[modes[sel]].copy() if modes is not None else None
            img = sample(
                net,
                y,
                torch.zeros(len(y), dtype=torch.long, device=y.device),
                seeds[sel],
                steps,
                guide,
                charts=charts,
                embedding=h,
                consistency=consistency,
            )
            out.append(np.rint(img * 255).astype(np.uint8))
        return np.concatenate(out)
