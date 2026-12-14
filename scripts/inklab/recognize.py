"""Independent reader trained only on real crops. Its labels are transcription labels."""

import argparse
import copy
import json
import time
from pathlib import Path

import numpy as np
import torch
from cool import pace
from torch import nn
from torch.nn import functional as F
from archive import ROOT, dataset
from blocks import Local, pack, seed_all, save_weights, load_weights, ema_update


class Residual(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.net = nn.Sequential(nn.LayerNorm(d), Local(d, d), nn.SiLU(), nn.Linear(d, d))

    def forward(self, x):
        return self.net(x) + x


class Reader(nn.Module):
    def __init__(self, n, d=64):
        super().__init__()
        self.a = nn.Sequential(nn.Linear(16, d), Residual(d), Residual(d))
        self.b = nn.Sequential(nn.Linear(d * 4, d * 2), Residual(2 * d), Residual(2 * d))
        self.c = nn.Sequential(
            nn.Linear(d * 8, 4 * d), Residual(4 * d), Residual(4 * d), nn.LayerNorm(4 * d)
        )
        self.head = nn.Linear(4 * d, n)

    def forward(self, x, features=False):
        h = self.a(pack((x - 0.15)[..., None] * 3, 4))
        h = self.b(pack(h))
        h = self.c(pack(h)).mean((1, 2))
        return (self.head(h), h) if features else self.head(h)


def make_reader(folder, device):
    cfg = json.loads((folder / "config.json").read_text())
    return load_weights(
        Reader(len(cfg["classes"]), cfg.get("d", 64)), folder / "model.safetensors", device
    ), cfg


@torch.inference_mode()
def recognize(net, x, batch=128):
    device = next(net.parameters()).device
    out, features = [], []
    for j in range(0, len(x), batch):
        z = torch.as_tensor(x[j : j + batch], device=device)
        z = z.float() / 255 if z.dtype == torch.uint8 else z
        p, h = net(z, True)
        pace(device)
        out.append(p.cpu().numpy())
        features.append(h.cpu().numpy())
    return np.concatenate(out), np.concatenate(features)


def train(a):
    start = time.time()
    seed_all(a.seed)
    cfg = json.loads((a.root / "scribe/config.json").read_text())
    folder = a.out or (a.root / ("kuzu-low-reader" if a.novel else "kuzu-reader"))
    if a.novel:
        support = np.load(a.support or a.root / "modes/support.npz")
        cfg["classes"] = support["codes"].tolist()
    folder.mkdir(exist_ok=True, parents=True)
    train = dataset(a.root, classes=cfg["classes"])
    if a.novel:
        assert train["key"] == support["key"].item()
        # Support reserved for the generator is not a reference for this reader.
        keep = np.ones(len(train["x"]), bool)
        keep[support["idx"].ravel()] = False
        train["x"] = train["x"][keep]
        train["y"] = train["y"][keep]
    val = dataset(a.root, split="val", classes=cfg["classes"])
    fit(a, folder, cfg["classes"], train, val, start)


def fit(a, folder, classes, train, val, start):
    dev = a.device
    x = torch.from_numpy(train["x"]).to(dev)
    y = torch.from_numpy(train["y"][:, 0] - 1).to(dev)
    n = len(classes)
    w = np.bincount(train["y"][:, 0])[train["y"][:, 0]] ** -0.65
    rng = np.random.default_rng(a.seed)
    ix = torch.from_numpy(rng.choice(len(x), (a.steps, a.batch), p=w / w.sum())).to(dev)
    vp = rng.permutation(len(val["x"]))[:12288]
    vi = torch.from_numpy(val["x"][vp]).to(dev)
    vy = val["y"][vp, 0] - 1
    freq = np.bincount(vy, minlength=n)
    net = Reader(n).to(dev)
    if getattr(a, "warm", False):
        warm = a.warm if isinstance(a.warm, str) else "kuzu-reader"
        src, info = make_reader(a.root / warm, "cpu")
        assert info["classes"] == classes
        net.load_state_dict(src.state_dict())
    elif a.novel:
        src, _ = make_reader(a.root / "kuzu-reader", "cpu")
        net.load_state_dict(
            {k: v for k, v in src.state_dict().items() if not k.startswith("head.")}, strict=False
        )
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    opt = torch.optim.AdamW(
        net.parameters(), lr=a.lr, betas=(0.9, 0.98), weight_decay=0.027, foreach=True
    )
    c = dict(
        novel=a.novel,
        classes=classes,
        key=train["key"],
        count=len(x),
        val_n=len(vi),
        steps=a.steps,
        batch=a.batch,
        seed=a.seed,
        lr=a.lr,
        parameters=sum(p.numel() for p in net.parameters()),
    )
    if getattr(a, "warm", False):
        from sources import hash_of

        c["from"] = hash_of(a.root / warm / "model.safetensors")
    (folder / "config.json").write_text(json.dumps(c, indent=1))
    print("n", len(x), n, "val", len(vi), "parameters", c["parameters"])
    best = 0
    first = 0
    path = folder / "resume.pt"
    if getattr(a, "resume", False) and path.is_file():
        ck = torch.load(path, weights_only=True, map_location="cpu")
        if c != ck["cfg"]:
            raise ValueError("incompatible reader checkpoint")
        net.load_state_dict(ck["model"])
        ema.load_state_dict(ck["ema"])
        opt.load_state_dict(ck["opt"])
        first = ck["step"]
        best = ck["best"]
        rng.bit_generator.state = ck["rng"]
        torch.set_rng_state(ck["cpu"])
        if dev == "cuda":
            torch.cuda.set_rng_state(ck["gpu"])
    for step in range(first + 1, a.steps + 1):
        for group in opt.param_groups:
            group["lr"] = float(
                a.lr
                * min(1, step / 400)
                * (0.13 + 0.87 * np.cos(step / a.steps * np.pi * 0.5) ** 2)
            )
        ind = ix[step - 1]
        a0 = x[ind].float() * (1 / 255)
        # Mild jitter. Translate zeros into the crop without wrapping text.
        sx, sy = rng.integers(7, size=2)
        a0 = F.pad(a0, (3, 3, 3, 3))[:, sy : sy + 64, sx : sx + 64]
        g = torch.rand((a.batch, 1, 1), device=dev)
        a0 = (a0 * (0.8 + 0.4 * g) + 0.04 * torch.randn_like(a0)).clamp(0, 1)
        pred = net(a0)
        loss = F.cross_entropy(pred, y[ind], label_smoothing=0.045)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 2)
        opt.step()
        if step % 4 == 0:
            ema_update(ema, net, min(0.975, 1 - 5 / (step + 6)))
        pace(dev)
        if step == 1 or step % 250 == 0:
            print(step, round(loss.item(), 5), round(time.time() - start, 1))
        if step % a.check == 0 or step == a.steps:
            with torch.inference_mode():
                preds = []
                for batch in vi.split(a.batch):
                    preds.append(ema(batch.float() / 255).argmax(1))
                    pace(dev)
                pred = torch.cat(preds).cpu().numpy()
            ok = pred == vy
            macro = (np.bincount(vy[ok], minlength=n) / np.maximum(freq, 1))[freq > 0].mean()
            report = dict(
                step=step,
                top1=float(ok.mean()),
                balanced=float(macro),
                sec=round(time.time() - start, 2),
            )
            print(report)
            with (folder / "history.jsonl").open("a") as f:
                print(json.dumps(report), file=f)
            if macro > best:
                best = float(macro)
                save_weights(ema, folder)
                (folder / "best.json").write_text(json.dumps(report))
            if getattr(a, "resume", False):
                tmp = folder / "resume.tmp"
                torch.save(
                    dict(
                        cfg=c,
                        model=net.state_dict(),
                        ema=ema.state_dict(),
                        opt=opt.state_dict(),
                        step=step,
                        best=best,
                        rng=rng.bit_generator.state,
                        cpu=torch.get_rng_state(),
                        gpu=torch.cuda.get_rng_state() if dev == "cuda" else None,
                    ),
                    tmp,
                )
                tmp.replace(path)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--novel", action="store_true")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--support", type=Path)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--batch", type=int, default=144)
    p.add_argument("--steps", type=int, default=15000)
    p.add_argument("--check", type=int, default=1000)
    p.add_argument("--lr", type=float, default=0.00095)
    p.add_argument("--seed", type=int, default=33973)
    args = p.parse_args()
    if args.support and not (args.out and args.novel):
        p.error("--support requires --novel and --out")
    train(args)
