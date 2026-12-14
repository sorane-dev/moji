"""Fine-tune a flow model for within-volume panel → disjoint letters."""

import argparse
import copy
import json
import math
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from torch.nn import functional as F

from blocks import ema_update, save_weights, seed_all
from cool import pace
from folio_basis import Brush, embedding
from folio_data import ROOT, folder, load, read, training_set
from folio_episodes import change, tokens
from folio_model import ReferenceNet
from folio_style import measure
from kuzu import BIAS, SIGMA
from modes import leave_out, train_charts
from sources import hash_of


def motion(x, t, noise):
    clean = (x - BIAS) / SIGMA
    a = t[:, None, None] * (math.pi / 2)
    s, c = a.sin(), a.cos()
    return c * noise + s * clean, c * clean - s * noise


class Episodes:
    def __init__(self, root, device, seed, total, batch, augment):
        base = folder(root)
        info = read(base / "episodes.json")
        path = base / "episodes.npz"
        assert info["sha"] == hash_of(path) and info["palette"] == hash_of(base / "palette.npz")
        data = training_set(root)
        assert info["train"] == data["key"]
        self.device = device
        self.x = torch.from_numpy(data.pop("x")).to(device)
        self.y = torch.from_numpy(data["y"]).to(device)
        self.chart = train_charts(root / "modes", device, data)
        with np.load(path) as z:
            self.plain = torch.from_numpy(z["plain"]).to(device)
            self.aug = torch.from_numpy(z["aug"]).to(device)
            self.params = torch.from_numpy(z["style"]).to(device)
            self.book = torch.from_numpy(z["book"]).to(device)
            self.goals = torch.from_numpy(z["goals"]).to(device)
        self.rng = np.random.default_rng(seed + 114)
        self.cues = torch.from_numpy(
            self.rng.integers(len(self.plain), size=(total, batch), dtype=np.int64)
        ).to(device)
        self.column = torch.from_numpy(
            self.rng.integers(self.goals.size(1), size=(total, batch), dtype=np.int64)
        ).to(device)
        self.info = info
        self.augment = augment

    def get(self, step):
        dev = self.device
        k = self.cues[step]
        i = self.goals[k, self.column[step]]
        raw = self.x[i]
        poses = self.params[k]
        labels = self.y[i]
        n = len(k)
        chart = leave_out(self.chart, i, raw)
        r = torch.rand((7, n), device=dev)
        noisy = r[0] < self.augment
        size = 1.0 + torch.floor((r[1] ** 0.58) * 16)
        style = torch.where(noisy[:, None, None], self.aug[k], self.plain[k]).float()
        x = raw.float() / 255.0
        if self.augment > 0:
            x = torch.where(noisy[:, None, None], change(raw, poses), x)
        erase = r[2] < 0.1
        no_text = (r[3] < 0.085) | erase
        no_style = erase | (r[4] < 0.12)
        ratio = 0.89 + 0.22 * r[5]
        mask = (r[6] < 0.84) & (~erase)
        chart = chart * (ratio * mask)[:, None, None]
        return (
            x,
            labels * (~no_text[:, None]),
            chart,
            style,
            size[:, None],
            no_style,
            noisy,
            self.book[k],
        )


def objective(model, episode, teacher):
    x, y, chart, panels, size, null, aug, book = episode
    n = len(x)
    dev = x.device
    v = model.adapter(panels, size)
    h = embedding(model.flow, y, v * (~null)[:, None])
    noise = torch.randn_like(x)
    t = (torch.arange(n, device=dev) + torch.rand(n, device=dev)) / n
    obs, true = motion(x, t, noise)
    zero = torch.zeros_like(book)
    pred = model.flow(obs, t, y, zero, chart, h)
    prior = model.flow.book(book).detach() - model.flow.book(zero).detach()
    match = ((v - prior).square().mean(1) * (~aug)).mean()
    return F.mse_loss(pred, true) + teacher * match


class Validation:
    """Monitor velocity on the same noise, pose and unseen support panels.
    Only the validation loss uses nearest training layouts. The generation
    benchmark instead draws layouts from labels and references alone.
    """

    def __init__(self, root, brush, device, batch):
        d, meta = load(root, "val", True)
        take = (d["rep"] < 2) | ((d["kind"] == 0) & (d["rep"] < 4))
        x = d["ink"][take]
        q = d["y"][take]
        nearest = brush.layout.nearest(x, q)
        cue = tokens(brush.space, measure(d["x"]), d["sy"])
        self.cue = torch.as_tensor(cue, device=device)
        self.b = torch.as_tensor(d["book"][take], device=device)
        self.y = torch.as_tensor(q[:, None], device=device)
        self.device = device
        self.batch = batch
        rng = np.random.default_rng(193342)
        chart = brush.layout.bank.avg[nearest]
        chart[rng.uniform(size=len(q)) < 0.18] = 0.0
        self.chart = torch.as_tensor(chart, device=device)
        self.t = torch.as_tensor(rng.uniform(size=len(q)).astype("float32"), device=device)
        noise = torch.as_tensor(rng.standard_normal(x.shape, dtype=np.float32), device=device)
        self.view, self.target = motion(
            torch.as_tensor(x, device=device).float() / 255.0, self.t, noise
        )
        self.group = d["kind"][take]
        self.info = meta["hashes"]

    @torch.inference_mode()
    def __call__(self, model):
        z = model.adapter(self.cue)
        totals = []
        for mode in ["aligned", "permuted", "absent"]:
            errors = []
            for i in range(0, len(self.b), self.batch):
                sl = slice(i, i + self.batch)
                b = self.b[sl]
                a = z[b] if mode == "aligned" else z[(b + 3) % len(z)]
                if mode == "absent":
                    a = a * 0.0
                token = embedding(model.flow, self.y[sl], a)
                v = model.flow(
                    self.view[sl],
                    self.t[sl],
                    self.y[sl],
                    torch.zeros_like(b),
                    self.chart[sl],
                    token,
                )
                errors.append((v - self.target[sl]).square().mean((1, 2)))
                pace(self.device)
            totals.append(torch.cat(errors).cpu().numpy())
        stats = np.stack(totals)

        def measure_group(v):
            return [round(float(m), 7) for m in v.mean(1)]

        good = stats[0]
        # Use conditioned loss alone. A larger gap could be caused by the
        # model merely getting worse on the shuffled or dropped controls.
        return float(good.mean()), dict(
            all=measure_group(stats),
            kana=measure_group(stats[:, self.group == 0]),
            kanji=measure_group(stats[:, self.group == 1]),
        )


def train(a):
    seed_all(a.seed)
    dev = a.device
    dest = a.out or a.root / "folio-flow"
    dest.mkdir(exist_ok=True, parents=True)
    candidates = Episodes(a.root, dev, a.seed, a.steps, a.batch, a.augment)
    brush = Brush(a.root, dev)
    val = Validation(a.root, brush, dev, a.batch)
    src = brush.cfg
    version = dict(
        classes=len(src["classes"]),
        books=len(src["books"]),
        d=src["d"],
        inputs=candidates.info["cues"],
        hidden=a.hidden,
    )
    model = ReferenceNet(**version)
    model.flow.load_state_dict(brush.net.state_dict())
    model.to(dev)
    model.flow.book.requires_grad_(False)
    del brush
    ema = copy.deepcopy(model).requires_grad_(False).eval()
    optim = torch.optim.AdamW(
        [dict(params=model.adapter.parameters()), dict(params=model.flow.parameters())],
        lr=a.lr,
        betas=(0.9, 0.97),
        weight_decay=0.016,
        foreach=True,
    )
    info = dict(
        network=version,
        steps=a.steps,
        batch=a.batch,
        seed=a.seed,
        lr=a.lr,
        flow_lr=a.flow_lr,
        check=a.check,
        augment=a.augment,
        teacher=a.teacher,
        targets=candidates.info,
        val=val.info,
        parameters=sum(p.numel() for p in model.parameters()),
        initial=hash_of(a.root / "modes/model.safetensors"),
    )
    print(info, flush=True)
    state = dest / "resume.pt"
    start = 0
    best = float("inf")
    history = []
    if a.resume and state.exists():
        saved = torch.load(state, map_location="cpu", weights_only=True)
        assert saved["config"] == info
        model.load_state_dict(saved["net"])
        ema.load_state_dict(saved["ema"])
        optim.load_state_dict(saved["opt"])
        start = saved["step"]
        history = saved["hist"]
        best = saved["best"]
        torch.set_rng_state(saved["rng"].cpu())
        if dev == "cuda":
            torch.cuda.set_rng_state(saved["gpu"].cpu())
        del saved
        print("resumed at", start)
    st = monotonic()
    for i in range(start + 1, a.steps + 1):
        u = i / a.steps
        lr = float((0.16 + 0.84 * np.cos(0.5 * np.pi * u) ** 2) * min(i / 350.0, 1.0))
        optim.param_groups[0]["lr"] = lr * a.lr
        optim.param_groups[1]["lr"] = lr * a.flow_lr * min(i / 1500.0, 1.0)
        value = objective(model, candidates.get(i - 1), a.teacher * max(1.0 - u * 1.75, 0.0))
        optim.zero_grad(set_to_none=True)
        value.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 2.5)
        optim.step()
        ema_update(ema, model, min(0.997, 1.0 - 10 / (10 + i)))
        pace(dev)
        if i % 120 == 0 or i == start + 1:
            gb = torch.cuda.max_memory_allocated() / 1e9 if dev == "cuda" else 0
            print(
                i,
                "loss",
                round(float(value.detach()), 7),
                "GB",
                round(gb, 2),
                "sec",
                round(monotonic() - st, 1),
                flush=True,
            )
        if i % a.check == 0 or i == a.steps:
            score, stats = val(ema)
            print("validation", i, stats, flush=True)
            history.append(dict(step=i, stats=stats, loss=score))
            if score < best:
                best = score
                save_weights(ema, dest)
                (dest / "config.json").write_text(
                    json.dumps(info | dict(selected=i, loss=score), indent=1) + "\n"
                )
            (dest / "history.json").write_text(json.dumps(history, indent=1) + "\n")
            temp = state.with_suffix(".tmp")
            torch.save(
                dict(
                    net=model.state_dict(),
                    ema=ema.state_dict(),
                    step=i,
                    hist=history,
                    opt=optim.state_dict(),
                    best=best,
                    config=info,
                    rng=torch.get_rng_state(),
                    gpu=torch.cuda.get_rng_state() if dev == "cuda" else None,
                ),
                temp,
            )
            temp.replace(state)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--device", choices=["cuda", "cpu"], default="cpu")
    p.add_argument("--steps", type=int, default=28800)
    p.add_argument("--check", type=int, default=1200)
    p.add_argument("--batch", type=int, default=72)
    p.add_argument("--hidden", type=int, default=128)
    p.add_argument("--lr", type=float, default=0.00085)
    p.add_argument("--flow-lr", type=float, default=0.000127)
    p.add_argument("--teacher", type=float, default=0.004)
    p.add_argument("--augment", type=float, default=0.38)
    p.add_argument("--seed", type=int, default=418265)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
