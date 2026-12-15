"""Predict how to set a vertical row before drawing its ink.

Factorize the decision for each character into crossing, allograph,
advance and density. Prior logits are independent empirical marginals.
Causal self-attention may use past decisions and one character of known
future text. A book is optional, never required in evaluation.
"""

import argparse
from pathlib import Path
import json
import copy
import math
import time
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from archive import ROOT
from blocks import load_weights, save_weights, ema_update, seed_all
from column_bank import FACTOR, GROUPS, load
from columns import rows

NAMES = ["contact", "form", "advance", "ink"]


def marginals(train, size):
    out = []
    for k, n in enumerate(FACTOR):
        tags = train["tags"][:, k]
        valid = tags >= 0
        y = train["y"][valid]
        stat = np.zeros((size, n))
        np.add.at(stat, (y, tags[valid]), 1.0)
        alpha = [13, 0, 23, 23][k]
        if alpha:
            stat += alpha * (stat.sum(0) / stat.sum())[None]
        else:
            stat[0, 0] = 1
        prob = stat / stat.sum(1, keepdims=True).clip(1)
        logit = np.log(prob.clip(1.0e-7))
        if k == 1:
            logit[prob == 0] = -1000.0
        out.append(logit.astype("float32"))
    return np.column_stack(out)


def tag_shift(h):
    return torch.cat([torch.zeros_like(h[:, :1]), h[:, :-1]], 1)


class Causal(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.norm = nn.LayerNorm(d)
        self.qkv = nn.Linear(d, d * 3)
        self.project = nn.Linear(d, d)
        self.ff = nn.Sequential(
            nn.LayerNorm(d), nn.Linear(d, 2 * d), nn.SiLU(), nn.Dropout(0.09), nn.Linear(2 * d, d)
        )

    def forward(self, x):
        b, n, d = x.shape
        q, k, v = self.qkv(self.norm(x)).reshape(b, n, 3, 4, d // 4).permute(2, 0, 3, 1, 4).unbind()
        weights = q @ k.transpose(-1, -2) * (4 / d) ** 0.5
        mask = torch.ones((n, n), device=x.device, dtype=torch.bool).triu(1)
        out = weights.masked_fill(mask, -1000.0).softmax(-1) @ v
        x = x + self.project(out.transpose(1, 2).reshape_as(x))
        return x + self.ff(x)


class Composer(nn.Module):
    def __init__(self, size, books, width=96):
        super().__init__()
        d = width
        self.register_buffer("priors", torch.empty(size, sum(FACTOR)))
        self.register_buffer("faces", torch.empty(size, GROUPS, 12))
        self.code = nn.Embedding(size, d, padding_idx=0)
        self.next = nn.Linear(d, d, bias=False)
        self.book = nn.Embedding(books + 1, d, padding_idx=0)
        self.decision = nn.ModuleList([nn.Embedding(n + 1, d, padding_idx=0) for n in FACTOR])
        self.coverage = nn.Linear(12, d)
        self.history = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, d))
        self.transform = nn.Sequential(Causal(d), Causal(d), nn.LayerNorm(d))
        self.condition = nn.ModuleList(
            [
                nn.Sequential(nn.LayerNorm(d), nn.Linear(d, d), nn.SiLU(), nn.Linear(d, n))
                for n in FACTOR
            ]
        )
        self.letter_style = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, 12))
        self.dropout = nn.Dropout(0.13)

    def context(self, y, book, tags, no_history=False):
        # The shifted branch contains all past variables. Pad an unknown
        # previous glyph with zeros, not a real position from another strip.
        z = self.code(y)
        u = self.faces[y, tags[:, :, 1].clamp(min=0)]
        past = z + 0.55 * self.coverage(u)
        for i, table in enumerate(self.decision):
            past = past + 0.45 * table(tags[:, :, i] + 1)
        state = tag_shift(self.history(past))
        if no_history:
            state = state * 0
        future = self.next(torch.cat([z[:, 1:], torch.zeros_like(z[:, :1])], 1))
        return self.transform(
            self.dropout(0.55 * z + 0.44 * future + 0.61 * self.book(book)[:, None] + state)
        )

    def factor(self, j, y, h, prior, tags):
        adjustment = self.condition[j](h)
        if j == 1:
            # A shared tilt across allographic groups. Slots have different
            # meanings for different letters, so use physical descriptors.
            tilt = self.letter_style(h)
            adjustment = 0.12 * adjustment + torch.einsum(
                "bntd,bnd->bnt", self.faces[y], tilt
            ) / math.sqrt(12)
        logits = prior + adjustment
        if j < 3:
            h = h + 0.56 * self.decision[j](tags[:, :, j] + 1)
            if j == 1:
                h = h + 0.59 * self.coverage(self.faces[y, tags[:, :, 1].clamp(min=0)])
        return logits, h

    def forward(self, y, b, tags, no_history=False):
        h = self.context(y, b, tags, no_history)
        scores = []
        for j, prior in enumerate(self.priors[y].split(FACTOR, dim=2)):
            logit, h = self.factor(j, y, h, prior, tags)
            scores.append(logit)
        return scores

    @torch.inference_mode()
    def choose(
        self,
        y,
        b,
        seed,
        links=None,
        base=False,
        temp=1.0,
        prefix=None,
        fixed=None,
        preference=None,
        per_location=None,
    ):
        """Sample left-to-right in temporal order, top-to-bottom on the page."""
        if not 0.1 <= temp <= 3.0:
            raise ValueError("字形の温度が範囲外です")
        device = self.priors.device
        y = torch.as_tensor(y, device=device, dtype=torch.long)
        b = torch.as_tensor(b, device=device, dtype=torch.long)
        history = 0
        n = y.size(1)
        if links is not None and np.shape(links) != (len(y), n - 1):
            raise ValueError("接続の数が違います")
        if prefix is not None:
            z, values = prefix
            history = z.shape[1]
            y = torch.cat([torch.as_tensor(z, device=device, dtype=torch.long), y], 1)
        tags = y.new_full((*y.shape, len(FACTOR)), -1)
        if prefix is not None:
            tags[:, :history] = torch.as_tensor(values, device=device, dtype=torch.long)
        # Each row owns its random stream regardless of the other candidates.
        rand = np.stack([np.random.default_rng(int(s) + 104613).random((n, 4)) for s in seed])
        levels = torch.as_tensor(rand, device=device, dtype=torch.float32)
        if links is not None:
            force = torch.as_tensor(links, device=device)
        for i in range(history, y.size(1)):
            k = i - history
            letter = y[:, i : i + 1]
            token = tags[:, i : i + 1]
            if not base:
                h = self.context(y, b, tags)[:, i : i + 1]
            priors = self.priors[letter].split(FACTOR, dim=2)
            for j, p in enumerate(priors):
                z = p if base else self.factor(j, letter, h, p, token)[0]
                if j == 1 and preference is not None:
                    z = z + preference[letter]
                if j == 1 and per_location is not None:
                    z = z + per_location[:, k : k + 1]
                q = (z / float(temp)).softmax(-1)
                label = (
                    (q.cumsum(-1) < levels[:, k, j, None, None]).sum(-1).clamp(max=q.size(2) - 1)
                )
                if fixed is not None and fixed[k][j] is not None:
                    label.fill_(fixed[k][j])
                if j == 0:
                    if k == n - 1:
                        label.fill_(-1)
                    elif links is not None:
                        label = torch.where(force[:, k : k + 1] >= 0, force[:, k : k + 1], label)
                token[:, :, j] = label
                if not base and j < 3:
                    h = self.factor(j, letter, h, p, token)[1]
        return tags[:, history:].cpu().numpy()


def platform(root, device="cpu", linked=False):
    folder = root / ("linked-plan" if linked else "column-plan")
    c = json.loads((folder / "config.json").read_text())
    net = Composer(c["size"], c["books"], c["width"])
    return load_weights(net, folder / "model.safetensors", device)


def strip(d, idx, n, drop=False, missing=None):
    p = idx[:, None] + np.arange(n)
    tags = d["tags"][p].copy()
    tags[:, -1, 0] = -1
    book = d["b"][idx].copy()
    if drop:
        book.fill(0)
    y = d["y"][p]
    if missing is not None:
        y = np.where(missing, d["original"][p], y)
        tags[:, :, 1] = np.where(missing, d["before"][p], tags[:, :, 1])
    return tuple(torch.as_tensor(v, dtype=torch.long) for v in [y, book, tags])


def entropy(scores, tags):
    return torch.stack(
        [
            F.cross_entropy(
                q.reshape(-1, q.shape[-1]),
                tags[:, :, j].reshape(-1),
                ignore_index=-1,
                reduction="none",
            ).reshape(tags.shape[:2])
            for j, q in enumerate(scores)
        ],
        -1,
    ) / math.log(2)


def score(net, x, mode):
    y, b, tags = x
    if mode == "independent":
        logits = net.priors[y].split(FACTOR, dim=2)
    else:
        logits = net(y, b, tags, no_history=mode == "local")
    return entropy(logits, tags)


@torch.inference_mode()
def check(net, samples):
    loss = 0.0
    net.eval()
    for sample in samples:
        loss += float(score(net, sample, "context").sum(2).mean())
    return loss / len(samples)


def fit(a):
    seed_all(a.seed)
    extra = getattr(a, "linked", False)
    folder = a.out or a.root / ("linked-plan" if extra else "column-plan")
    folder.mkdir(parents=True, exist_ok=True)
    if extra:
        from linked_bank import linked
        from sources import hash_of

        base = a.root / "linked-bank"
        cfg = json.loads((base / "config.json").read_text())
        assert cfg["bank"] == hash_of(base / "bank.npz")
        train = linked(a.root, "train")
        valid = linked(a.root, "val")
        initial = platform(a.root)
        model = Composer(cfg["size"], initial.book.num_embeddings - 1, a.width)
        state = initial.state_dict()
        with np.load(base / "bank.npz") as z:
            state["code.weight"] = state["code.weight"][torch.from_numpy(z["parent"])]
            state["faces"] = torch.from_numpy(z["features"])
            state["priors"] = torch.from_numpy(z["priors"])
        model.load_state_dict(state)
    else:
        train = load(a.root, "train")
        valid = load(a.root, "val")
        cfg = json.loads((a.root / "column-bank/config.json").read_text())
        model = Composer(len(cfg["classes"]) + 1, len(cfg["books"]), a.width)
        model.priors.copy_(torch.from_numpy(marginals(train, model.priors.size(0))))
        with np.load(a.root / "column-bank/bank.npz") as z:
            model.faces.copy_(torch.from_numpy(z["features"]))
    ema = copy.deepcopy(model).eval().requires_grad_(False)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.04, betas=(0.9, 0.96))
    rng = np.random.default_rng(a.seed)
    lengths = np.arange(2, 10)
    pools = {n: rows(train, n) for n in lengths}
    val = []
    for n in [3, 5, 8]:
        subset = rows(valid, n, True)
        # Validation is a separate set of books. Never use a measured
        # pitch/ink value from validation or test as an image prior.
        take = rng.choice(subset, min(420, len(subset)), False)
        val.extend(strip(valid, ix, n, True) for ix in np.array_split(take, 6))
    cfg = dict(
        size=model.priors.size(0),
        books=model.book.num_embeddings - 1,
        width=a.width,
        steps=a.steps,
        batch=a.batch,
        lr=a.lr,
        seed=a.seed,
        source=cfg["bank"],
        params=sum(p.numel() for p in model.parameters()),
    )
    if extra:
        cfg.update(
            from_model=hash_of(a.root / "column-plan/model.safetensors"),
            omit=a.omit,
            linked=True,
            check=a.check,
        )
    path = folder / "resume.pt"
    best = float("inf")
    start = 0
    if path.is_file() and a.resume:
        state = torch.load(path, map_location="cpu", weights_only=True)
        assert state["config"] == cfg
        model.load_state_dict(state["net"])
        ema.load_state_dict(state["ema"])
        opt.load_state_dict(state["opt"])
        torch.set_rng_state(state["torch"])
        rng.bit_generator.state = state["rng"]
        start = state["step"]
        best = state["best"]
    (folder / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    t = time.monotonic()
    print(cfg, "start", start, flush=True)
    for i in range(start + 1, a.steps + 1):
        for group in opt.param_groups:
            group["lr"] = (
                a.lr * min(1, i / 260) * (0.12 + 0.88 * math.cos(i * math.pi * 0.5 / a.steps) ** 2)
            )
        n = int(rng.choice(lengths, p=[0.12, 0.15, 0.17, 0.16, 0.14, 0.10, 0.08, 0.08]))
        incomplete = rng.random((a.batch, n)) < a.omit if extra else None
        y, b, tags = strip(train, rng.choice(pools[n], a.batch), n, missing=incomplete)
        b[torch.rand(len(y)) < 0.49] = 0
        pred = model(y, b, tags)
        loss = entropy(pred, tags).sum(2).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if i % 2 == 0:
            ema_update(ema, model, min(0.969, 1 - 4 / (i + 5)))
        if i in (1, 25) or i % 300 == 0:
            print(i, float(loss.detach()), round(time.monotonic() - t, 1), flush=True)
        if i % a.check == 0 or i == a.steps:
            bits = check(ema, val)
            step = dict(step=i, validation_bits=bits)
            print(step, flush=True)
            if bits < best:
                best = bits
                save_weights(ema, folder)
                (folder / "best.json").write_text(json.dumps(step))
            with (folder / "history.jsonl").open("a") as f:
                print(json.dumps(step), file=f)
            tmp = path.with_suffix(".tmp")
            torch.save(
                dict(
                    step=i,
                    net=model.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                    torch=torch.get_rng_state(),
                    rng=rng.bit_generator.state,
                    best=best,
                    config=cfg,
                ),
                tmp,
            )
            tmp.replace(path)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument(
        "--linked", action="store_true", help="use explicit allograph labels on annotated tiles"
    )
    p.add_argument("--omit", type=float, default=0.21)
    p.add_argument("--width", type=int, default=96)
    p.add_argument("--lr", type=float, default=0.00081)
    p.add_argument("--batch", type=int, default=48)
    p.add_argument("--check", type=int, default=600)
    p.add_argument("--steps", type=int, default=14400)
    p.add_argument("--seed", type=int, default=181307)
    p.add_argument("--resume", action="store_true")
    fit(p.parse_args())
