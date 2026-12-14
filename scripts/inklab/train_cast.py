"""Paired support learning. Never look up the requested character at inference."""

import argparse
import copy
import json
import math
from pathlib import Path
from shutil import copyfile
from time import monotonic

import numpy as np
import torch

from blocks import ema_update, save_weights, seed_all
from cast_data import PROBES
from cast_model import Cast, Space, tensors, loss, alpha, undo
from cool import pace
from print_data import Face, distance
from sources import ROOT, hash_of, fonts


def read_npz(file):
    with np.load(file) as z:
        return dict(z)


class Episodes:
    def __init__(self, root, device):
        self.device = device
        self.folder = root / "cast-episodes"
        self.plan = root / "cast-guides"
        cfg = json.loads((self.folder / "training.json").read_text())
        self.cfg = cfg
        assert cfg["probes"] == PROBES and cfg["plan"] == hash_of(self.plan / "config.json")
        assert cfg["table"] == hash_of(self.folder / "train.npz")
        assert cfg["space"] == hash_of(self.folder / "space.npz")
        self.space = Space.load(self.folder / "space.npz")
        table = read_npz(self.folder / "train.npz")
        fam = table["family"]
        assert np.all(fam[1:] >= fam[:-1])
        count = np.bincount(fam)
        assert (count > 0).all() and len(count) == len(cfg["names"])
        print(
            "training",
            cfg["n"],
            "glyphs",
            cfg["library"],
            "styles",
            len(count),
            "range",
            count.min(),
            count.max(),
            flush=True,
        )

        def cast(v):
            a = torch.as_tensor(v, device=device)
            return a.float() if a.is_floating_point() else a

        self.first = cast(np.cumsum(count) - count)
        self.count = cast(count)
        self.t = {
            k: cast(v) for k, v in table.items() if k not in ("face_names", "family", "letters")
        }
        self.side = torch.arange(2, device=device)
        self.place = cast(read_npz(self.plan / "placement.npz")["pos"])
        guidefile = self.plan / "ink.npy"
        assert hash_of(guidefile) == json.loads((self.plan / "config.json").read_text())["ink"]
        self.images = cast(np.load(guidefile))
        self.fields = torch.empty(cfg["library"], 2, 128, 128, device=device, dtype=torch.uint8)
        offset = 0
        for i, name in enumerate(cfg["names"]):
            f = root / "cast-bank" / name
            assert cfg["source"][i] == hash_of(f / "config.json")
            meta = json.loads((f / "config.json").read_text())
            assert meta["data"] == hash_of(f / "fields.npy")
            a = np.load(f / "fields.npy", mmap_mode="c")
            self.fields[offset : offset + len(a)].copy_(torch.from_numpy(a))
            offset += len(a)
            if i % 4 == 3:
                pace(device)
        assert offset == len(self.fields)

    def sample(self, n):
        # Balance faces, then sample a character and two companions.
        t = self.t
        dev = self.device
        fam = torch.randint(len(self.first), (n,), device=dev)
        rows = self.first[fam] + (torch.rand(n, device=dev) * self.count[fam]).long()
        tasks = t["tasks"][rows]
        content = self.images[tasks]
        where = self.place[tasks]
        r = torch.rand(n, 2, device=dev)
        rank = (r > 0.78).long() + (r > 0.90).long()

        def donors(name):
            return t[name][rows[:, None], self.side, rank]

        examples = self.fields[donors("guides"), self.side]
        vertical = t["vertical"][rows]
        style = t["style"][fam] + torch.randn(n, t["style"].size(1), device=dev) * 0.037
        # Mechanical fallback with no adaptive impression is a trained path.
        visible = (torch.rand(n, 2, device=dev) > 0.08) & (torch.rand(n, 1, device=dev) > 0.12)
        answer = self.fields[t["target"][rows]].amax(1)
        x = (content, examples, where, donors("box"), donors("base"), style, vertical, visible)
        return x, (answer.float() - 128.0) / 20.0


def validations(root, space, device, limit=128):
    path = root / "cast-episodes/val-val"
    files = fonts(root)
    cfg = json.loads((path / "inputs.json").read_text())
    assert cfg["group"] == "val" and cfg["split"] == "val"
    r = np.random.default_rng(421472)
    for name, sha in cfg["files"].items():
        file = path / (name + ".npz")
        assert hash_of(file) == sha
        data = read_npz(file)
        order = np.sort(r.permutation(len(data["queries"]))[:limit])
        subset = {
            k: data[k][order]
            for k in ("queries", "content", "samples", "layout", "base", "box", "vertical")
        }
        subset["chart"] = data["chart"]
        x = tensors(subset, space, device)
        face = Face(files[name])
        truth = undo(
            np.stack([distance(face.draw(c)) for c in subset["queries"]]), subset["vertical"]
        )
        yield name, x, torch.as_tensor(truth.clip(-6.35, 6.35), device=device)


@torch.inference_mode()
def validate(net, cache, batch, device):
    all_values = []
    scores = {}
    for name, x, y in cache:
        face = []
        for i in range(0, len(y), batch):
            a = y[i : i + batch]
            out = net(*(v[i : i + batch] for v in x))
            v = out["field"]
            gold = a >= 0

            def iou(t):
                ink = t >= 0
                return ((gold & ink).sum((1, 2)) / (gold | ink).sum((1, 2)).clamp_min(1)).mean()

            tone = (alpha(v).mean((1, 2)) - alpha(a).mean((1, 2))).abs().mean()
            face.append(
                torch.stack(
                    [
                        loss(out, a),
                        iou(v),
                        iou(out["hint"]),
                        iou(out["affine"]),
                        iou(out["free"]),
                        tone,
                    ]
                )
            )
            pace(device)
        weights = torch.tensor([len(b) for b in y.split(batch)], device=device) / len(y)
        values = (torch.stack(face) * weights[:, None]).sum(0)
        all_values.append(values)
        scores[name] = values.cpu().tolist()
    mean = torch.stack(all_values).mean(0)
    return dict(zip(("loss", "iou", "hint", "affine", "free", "area"), mean.cpu().tolist())), scores


def train(root, device, d, batch, steps, check, seed, out, lr, val_size):
    seed_all(seed)
    folder = out or root / "cast"
    folder.mkdir(exist_ok=True, parents=True)
    train = Episodes(root, device)
    cache = list(validations(root, train.space, device, val_size))
    dim = train.t["style"].size(1)
    net = Cast(d=d, dim=dim).to(device)
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    print("parameters", sum(p.numel() for p in net.parameters()), flush=True)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, betas=(0.9, 0.985), weight_decay=0.012)
    best = -1.0e6
    start = monotonic()
    hist = []
    running = []
    copyfile(train.folder / "space.npz", folder / "space.npz")
    for i in range(1, steps + 1):
        x, goal = train.sample(batch)
        outp = net(*x)
        cost = loss(outp, goal)
        rate = lr * min(1.0, i / 600) * (0.067 + 0.933 * math.cos(i / steps * math.pi * 0.5) ** 2)
        for group in opt.param_groups:
            group["lr"] = rate
        opt.zero_grad(set_to_none=True)
        cost.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 0.85)
        opt.step()
        ema_update(ema, net, min(0.995, i / (i + 1)))
        pace(device)
        running.append(float(cost.detach()))
        if i % 120 == 0 or i in (1, steps):
            stamp = round(monotonic() - start, 1)
            mem = round(torch.cuda.max_memory_allocated() / 2**30, 3) if device == "cuda" else 0
            value = float(np.mean(running))
            print(i, "loss", round(value, 6), "time", stamp, "GB", mem, flush=True)
            if not np.isfinite(value):
                raise ValueError("loss diverged")
            running = []
        if i % check == 0 or i == steps:
            v, details = validate(ema, cache, batch, device)
            merit = v["iou"] - 1.2 * v["area"] + 0.14 * v["hint"] - 0.035 * v["loss"]
            print("validation", i, {k: round(z, 5) for k, z in v.items()}, flush=True)
            hist.append(dict(step=i, **v, faces=details))
            (folder / "history.json").write_text(json.dumps(hist, indent=1) + "\n")
            if merit > best:
                best = merit
                save_weights(ema, folder)
                cfg = dict(
                    d=d,
                    dim=dim,
                    seed=seed,
                    lr=lr,
                    check=check,
                    steps=steps,
                    batch=batch,
                    selected=i,
                    score=merit,
                    validation=v,
                    val_size=val_size,
                    training=hash_of(train.folder / "training.json"),
                    space=train.cfg["space"],
                    source=json.loads((train.plan / "config.json").read_text())["sources"],
                    probes=PROBES,
                )
                (folder / "config.json").write_text(
                    json.dumps(cfg, indent=1, ensure_ascii=False) + "\n"
                )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--device", choices=["cuda", "cpu"], default="cpu")
    ap.add_argument("--d", type=int, default=64)
    ap.add_argument("--batch", type=int, default=24)
    ap.add_argument("--steps", type=int, default=38400)
    ap.add_argument("--check", type=int, default=960)
    ap.add_argument("--val-size", type=int, default=128)
    ap.add_argument("--seed", type=int, default=448724)
    ap.add_argument("--lr", type=float, default=0.00071)
    ap.add_argument("--out", type=Path)
    train(**vars(ap.parse_args()))
