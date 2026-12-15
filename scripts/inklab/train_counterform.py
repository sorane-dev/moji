"""Learn corrections to paired contours in real glyphs from both families.

The development subset for the point loss holds out rows of this training
table only. Donors, input predictors and templates are shared: it is NOT an
estimate of performance on unseen glyphs. That is measured by composing
and printing whole fonts in a separate process.
"""

from argparse import ArgumentParser
import copy
from collections import defaultdict
from pathlib import Path
from time import monotonic
import json
import math

import numpy as np
import torch

from blocks import ema_update, seed_all, save_weights
from cool import pace
from counterform_features import GROUPS
from counterform import Model, objective
from pieces_data import STYLES
from sources import ROOT, hash_of


class Samples:
    def __init__(self, root, device="cpu", limit=0, vector=False):
        self.device = device
        self.version = {}
        self.training = defaultdict(list)
        self.probe = defaultdict(list)
        batches = defaultdict(list)
        base = 0
        for style in STYLES:
            folder = root / "counterform-data" / style
            maps = root / "rays-data" / style if vector else folder
            stamp = maps / "features.json"
            version = json.loads(stamp.read_text())
            assert version["source"] == hash_of(folder / "config.json")
            config = json.loads((folder / "config.json").read_text())
            assert config["traces"] == hash_of(folder / "traces.npz")
            self.version[style] = hash_of(stamp)
            with np.load(folder / "traces.npz") as f:
                count = limit or len(f["rows"])
                rows = f["rows"][:count]
                offset = f["offset"][: count + 1]
                vectors = f["points"][: offset[-1]]
            assert len(rows) + 1 == len(offset)
            for name, digest in version["files"].items():
                path = maps / (name + ".npy")
                assert digest == hash_of(path)
                arr = np.load(path, mmap_mode="r")[: offset[-1]]
                batches[name].append(torch.as_tensor(np.array(arr), device=device))
            batches["target"].append(
                torch.as_tensor(
                    vectors[:, 2:4] - (vectors[:, 6:8] if vector else vectors[:, :2]), device=device
                )
            )
            importance = np.ones(len(vectors), np.float32)
            for r, (i, j) in zip(rows, zip(offset[:-1], offset[1:], strict=True), strict=True):
                n = j - i
                bucket = next(int(k) for k in GROUPS if k >= n)
                # Same glyph on the two faces goes to the same side.
                save = (int(r[0]) * 11400714819323198485 % (2**64)) % 27 == 4
                table = self.probe if save else self.training
                table[bucket].append([base + i, n])
                center = i + r[2]
                if r[3] == 0:
                    importance[i:center] = 0.38
                if r[4] == 0:
                    importance[center:j] = 0.38
            batches["weight"].append(torch.tensor(importance, device=device))
            base += len(vectors)
        for name, parts in batches.items():
            setattr(self, name, torch.cat(parts))
            parts.clear()
        for table in (self.training, self.probe):
            for key in table:
                table[key] = np.asarray(table[key], np.int64)
        self.shapes = sorted(self.training)
        n = np.asarray([len(self.training[k]) for k in self.shapes], float)
        self.probability = n / n.sum()
        print("points", base, "buckets", dict(zip(self.shapes, n.astype(int).tolist())), flush=True)

    def get(self, bucket, ids):
        index = torch.as_tensor(ids, dtype=torch.long, device=self.device)
        nodes = torch.arange(bucket, device=self.device)[None, :]
        include = nodes < index[:, 1:]
        where = index[:, :1] + torch.where(include, nodes, 0)
        z = self.shape[where].float()
        graph = self.graph[where].long()
        truth = self.target[where]
        weight = self.weight[where] * include
        return (z, self.profile[where], graph, include), truth, weight

    def batch(self, rng, batch):
        bucket = int(rng.choice(self.shapes, p=self.probability))
        group = self.training[bucket]
        selection = group[rng.integers(0, len(group), size=batch)]
        return self.get(bucket, selection)


@torch.inference_mode()
def check(model, data, batch):
    total = torch.zeros(6, dtype=torch.float64, device=data.device)
    model.eval()
    for bucket in sorted(data.probe):
        group = data.probe[bucket]
        for j in range(0, len(group), batch):
            args, real, weight = data.get(bucket, group[j : j + batch])
            delta, log = model(*args)
            before = real.abs().mean(-1)
            after = (real - delta).abs().mean(-1)
            other = weight == 1
            total += torch.stack(
                [
                    weight.sum(),
                    (before * weight).sum(),
                    (after * weight).sum(),
                    other.sum(),
                    (before * other).sum(),
                    (after * other).sum(),
                ]
            )
            if data.device == "cuda":
                pace("cuda")
    n, a, b, m, c, d = total.cpu().tolist()
    return dict(
        points=int(m),
        initial=a / n,
        mean=b / n,
        matched_initial=c / max(1, m),
        matched=d / max(1, m),
    )


def train(a):
    seed_all(a.seed)
    started = monotonic()
    data = Samples(a.root, a.device, a.limit, a.vector)
    rng = np.random.default_rng(a.seed)
    path = a.out or a.root / (
        "rays-plain" if a.plain else "rays-model" if a.vector else "counterform"
    )
    path.mkdir(parents=True, exist_ok=True)
    options = dict(d=a.width, layers=a.layers, vector=a.vector, plain=a.plain)
    model = Model(**options).to(a.device)
    shadow = copy.deepcopy(model).requires_grad_(False).eval()
    opt = torch.optim.AdamW(
        model.parameters(), lr=a.lr, betas=(0.9, 0.97), weight_decay=0.023, foreach=True
    )
    cfg = dict(
        seed=a.seed,
        structure=options,
        batch=a.batch,
        limit=a.limit,
        check=a.check,
        parameters=sum(v.numel() for v in model.parameters()),
        sources=data.version,
        steps=a.steps,
        lr=a.lr,
        device=a.device,
    )
    print(cfg, round(monotonic() - started, 2), flush=True)
    best = 1.0e12
    start = 0
    state = path / "state.pt"
    if a.resume and state.exists():
        info = torch.load(state, map_location=a.device, weights_only=False)
        assert cfg == info["config"]
        start, best = info["step"], info["best"]
        model.load_state_dict(info["net"])
        shadow.load_state_dict(info["ema"])
        opt.load_state_dict(info["opt"])
        rng.bit_generator.state = info["numpy"]
        torch.set_rng_state(info["cpu"].cpu())
        if a.device == "cuda":
            torch.cuda.set_rng_state(info["gpu"].cpu())
        del info
    elif state.exists():
        raise ValueError("use --resume or a different --out")
    else:
        (path / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    loss_sum = 0.0
    seen = 0
    for step in range(start + 1, a.steps + 1):
        args, target, weight = data.batch(rng, a.batch)
        for g in opt.param_groups:
            g["lr"] = (
                a.lr
                * min(1.0, 0.12 + step / 400)
                * (0.15 + 0.85 * math.cos(step * math.pi * 0.5 / a.steps) ** 2)
            )
        opt.zero_grad(set_to_none=True)
        output = model(*args)
        loss = objective(output, target, weight, args[2])
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.5)
        opt.step()
        ema_update(shadow, model, min(0.992, step / (step + 14)))
        loss_sum = loss_sum + loss.detach()
        seen += 1
        if a.device == "cuda":
            pace(a.device)
        if step in (1, 8, 50, 100) or step % 200 == 0 or step == a.steps:
            x = float(loss_sum) / seen
            if not math.isfinite(x):
                raise RuntimeError("nonfinite training loss")
            print(step, round(x, 5), round(monotonic() - started, 2), flush=True)
            loss_sum, seen = 0.0, 0
        if step % a.check == 0 or step == a.steps:
            report = check(shadow, data, a.batch)
            report.update(
                step=step,
                peak_mib=torch.cuda.max_memory_allocated() // 2**20 if a.device == "cuda" else 0,
            )
            report["score"] = 0.5 * (report["mean"] + report["matched"])
            print(report, flush=True)
            with (path / "history.jsonl").open("a") as file:
                file.write(json.dumps(report) + "\n")
            if report["score"] < best:
                save_weights(shadow, path)
                best = report["score"]
                (path / "best.json").write_text(json.dumps(report, indent=1) + "\n")
            if a.resume:
                torch.save(
                    dict(
                        config=cfg,
                        step=step,
                        net=model.state_dict(),
                        ema=shadow.state_dict(),
                        opt=opt.state_dict(),
                        best=best,
                        numpy=rng.bit_generator.state,
                        cpu=torch.get_rng_state(),
                        gpu=torch.cuda.get_rng_state() if a.device == "cuda" else None,
                    ),
                    path / "partial.pt",
                )
                (path / "partial.pt").replace(state)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--out", type=Path)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument(
        "--vector", action="store_true", help="predict all movement from contours without an image"
    )
    p.add_argument("--plain", action="store_true", help="mask the optical profile as an ablation")
    p.add_argument("--lr", type=float, default=0.00073)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--seed", type=int, default=87397)
    p.add_argument("--check", type=int, default=800)
    p.add_argument("--steps", type=int, default=24000)
    p.add_argument("--width", type=int, default=96)
    p.add_argument("--layers", type=int, default=4)
    p.add_argument("--resume", action="store_true")
    a = p.parse_args()
    if a.plain and not a.vector:
        p.error("pass --vector when disabling the ray profiles")
    if a.limit and not a.out:
        p.error("provide --out for a partial training set")
    train(a)
