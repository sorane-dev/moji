"""Train a differential label (reading plus annotated form) in Scribe.
All layouts use only training records and subtract the query before use.
"""

import argparse
import copy
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from torch.nn import functional as F

from blocks import ema_update, save_weights, seed_all
from cool import pace
from jibo_bank import Forms
from jibo_model import Spelling
from jibo_records import open_set
from kuzu import load_scribe
from modes import leave_out, shrink
from sources import ROOT, hash_of
from train_folio import motion


class Batch:
    def __init__(self, a, forms):
        data, meta = open_set(a.root, "train")
        self.key = data["key"]
        assert len(forms.entries) == len(meta["classes"])
        dev = a.device
        self.x = torch.from_numpy(data["x"]).to(dev)
        self.s = torch.from_numpy(data["sound"][:, None]).to(dev)
        self.b = torch.from_numpy(data["b"].astype(np.int64)).to(dev)
        self.v = torch.from_numpy(data["y"]).to(dev)
        with np.load(a.root / "jibo/train-bank.npz") as z:
            assert z["key"].item() == self.key
            assert np.array_equal(forms.fine[z["ix"]], data["y"][:, 0])
            self.chart = (
                torch.from_numpy(z["ix"]).to(dev),
                torch.from_numpy(z["sums"]).to(dev),
                torch.tensor(forms.freq, dtype=torch.float32, device=dev),
            )
        v = data["y"][:, 0]
        w = np.bincount(v)[v] ** (-a.balance)
        ix = np.random.default_rng(a.seed + 991).choice(len(w), (a.steps, a.batch), p=w / w.sum())
        self.indices = torch.as_tensor(ix, device=dev)
        self.device = dev
        self.drop = a.drop

    def loss(self, net, step):
        i = self.indices[step]
        n = len(i)
        dev = self.device
        raw = self.x[i]
        chart = leave_out(self.chart, i, raw)
        x = raw.float() / 255.0
        z = torch.randn_like(x)
        t = (torch.arange(n, device=dev) + torch.rand(n, device=dev)) / n
        obs, true = motion(x, t, z)
        r = torch.rand((6, n), device=dev)
        nonempty = r[0] >= 0.1
        book = self.b[i] * (nonempty & (r[1] > 0.28))
        text = nonempty & (r[2] > 0.06)
        y = self.s[i] * text[:, None]
        v = self.v[i] * (text & (r[3] > 0.16))[:, None]
        keep = nonempty & (r[4] >= self.drop)
        chart = chart * (keep * (0.88 + 0.24 * r[5]))[:, None, None]
        pred = net.flow(obs, t, y, book, chart, net.code(y, v))
        return F.mse_loss(pred, true)


class Validation:
    """Equal contributions from each form represented by at least 12 records.
    No validation drawing is available to the generator in the later trials.
    """

    def __init__(self, root, forms, device, batch):
        data, meta = open_set(root, "val")
        self.key = data["key"]
        choice = meta["evaluation"]["val"]["common"]
        rng = np.random.default_rng(5_280_430)
        ys = data["y"][:, 0]
        idx = np.concatenate(
            [rng.choice(np.flatnonzero(ys == v), 12, replace=False) for v in choice]
        )
        x = data["x"][idx]
        sketches = shrink(x)
        layout = np.zeros_like(sketches)
        for j, v in enumerate(choice):
            candidates = forms.avg[forms.leaves[v]]
            s = slice(j * 12, j * 12 + 6)
            best = ((candidates[None] - sketches[s, None]) ** 2).mean((2, 3)).argmin(1)
            layout[s] = candidates[best]
        self.chart = torch.as_tensor(layout, dtype=torch.float32, device=device)
        self.s = torch.as_tensor(data["sound"][idx, None], device=device)
        self.v = torch.as_tensor(ys[idx, None], device=device)
        self.b = torch.zeros(len(idx), device=device, dtype=torch.long)
        self.batch = batch
        self.dev = device
        self.t = torch.as_tensor(rng.uniform(size=len(x)).astype("float32"), device=device)
        noise = torch.as_tensor(rng.standard_normal(x.shape, dtype=np.float32), device=device)
        self.x, self.goal = motion(torch.as_tensor(x, device=device).float() / 255.0, self.t, noise)

    @torch.inference_mode()
    def __call__(self, net):
        totals = []
        for use in (1, 0):
            errors = []
            for j in range(0, len(self.b), self.batch):
                s = slice(j, j + self.batch)
                h = net.code(self.s[s], self.v[s] * use)
                y = net.flow(self.x[s], self.t[s], self.s[s], self.b[s], self.chart[s], h)
                errors.append((y - self.goal[s]).square().mean((1, 2)))
                pace(self.dev)
            totals.append(torch.cat(errors).cpu().numpy())
        by = np.stack(totals).reshape(2, -1, 2, 6).mean((1, 3))
        losses = {k: [round(float(r), 7) for r in row] for k, row in zip(["tag", "transcript"], by)}
        return float(by[0].mean()), losses


def train(a):
    seed_all(a.seed)
    dev = a.device
    dest = a.out or a.root / "jibo-model"
    dest.mkdir(exist_ok=True, parents=True)
    forms = Forms(a.root)
    samples = Batch(a, forms)
    val = Validation(a.root, forms, dev, a.batch)
    initial, src = load_scribe(a.root / "modes")
    version = dict(
        sounds=len(src["classes"]), books=len(src["books"]), d=src["d"], variants=len(forms.entries)
    )
    net = Spelling(**version)
    net.flow.load_state_dict(initial.state_dict())
    del initial
    # Keep book vectors in the coordinate system of the original model.
    net.flow.book.requires_grad_(False)
    net.to(dev)
    ema = copy.deepcopy(net).requires_grad_(False).eval()
    opt = torch.optim.AdamW(
        [dict(params=net.variant.parameters()), dict(params=net.flow.parameters())],
        lr=a.lr,
        betas=(0.9, 0.97),
        weight_decay=0.013,
        foreach=True,
    )
    info = dict(
        network=version,
        steps=a.steps,
        check=a.check,
        batch=a.batch,
        lr=a.lr,
        flow_lr=a.flow_lr,
        balance=a.balance,
        drop=a.drop,
        seed=a.seed,
        source=forms.catalog["source"],
        bank=hash_of(a.root / "jibo/bank.npz"),
        train=samples.key,
        val=val.key,
        initial=hash_of(a.root / "modes/model.safetensors"),
        parameters=sum(x.numel() for x in net.parameters()),
    )
    print(info, flush=True)
    state = dest / "resume.pt"
    start = 0
    best = float("inf")
    history = []
    if a.resume and state.exists():
        saved = torch.load(state, map_location="cpu", weights_only=True)
        if saved["config"] != info:
            raise ValueError("cannot resume with different settings or train data")
        net.load_state_dict(saved["net"])
        ema.load_state_dict(saved["ema"])
        opt.load_state_dict(saved["opt"])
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
        lr = float((0.19 + 0.81 * np.cos(0.5 * np.pi * i / a.steps) ** 2) * min(i / 240.0, 1.0))
        opt.param_groups[0]["lr"] = lr * a.lr
        opt.param_groups[1]["lr"] = lr * a.flow_lr * min(i / 700.0, 1.0)
        value = samples.loss(net, i - 1)
        opt.zero_grad(set_to_none=True)
        value.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 2.5)
        opt.step()
        ema_update(ema, net, min(0.997, 1.0 - 10 / (10 + i)))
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
            print("validation", i, round(score, 7), stats, flush=True)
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
                    net=net.state_dict(),
                    ema=ema.state_dict(),
                    step=i,
                    hist=history,
                    opt=opt.state_dict(),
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
    p.add_argument("--steps", type=int, default=24000)
    p.add_argument("--check", type=int, default=960)
    p.add_argument("--batch", type=int, default=76)
    p.add_argument("--lr", type=float, default=0.0027)
    p.add_argument("--flow-lr", type=float, default=0.00017)
    p.add_argument("--balance", type=float, default=0.6)
    p.add_argument("--drop", type=float, default=0.37)
    p.add_argument("--seed", type=int, default=4_813_087)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
