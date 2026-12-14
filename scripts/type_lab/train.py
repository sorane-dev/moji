"""Train the type design model with PyTorch (ROCm uses device cuda)."""

import argparse
import json
import math
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
import torch.nn.functional as F
from prepare import LAB, digest
from safetensors.torch import save_file
from torch import nn


class Block(nn.Module):
    """Pre-norm self attention on the stroke graph, invariant to input ordering."""

    def __init__(self):
        super().__init__()
        self.norm = nn.LayerNorm(64)
        self.qkv = nn.Linear(64, 192)
        self.relation = nn.Embedding(16, 4)
        nn.init.zeros_(self.relation.weight)
        self.project = nn.Linear(64, 64)
        self.post = nn.LayerNorm(64)
        self.ff = nn.Sequential(nn.Linear(64, 128), nn.SiLU(), nn.Linear(128, 64))

    def forward(self, x, rel, mask):
        batch, length, _ = x.shape
        q, k, v = (
            self.qkv(self.norm(x)).view(batch, length, 3, 4, 16).permute(2, 0, 3, 1, 4)
        )
        weights = (q @ k.transpose(-2, -1)) * 0.25 + self.relation(rel).permute(
            0, 3, 1, 2
        )
        weights = weights.masked_fill(~mask[:, None, None, :], -1e4).softmax(dim=-1)
        v = (weights @ v).transpose(1, 2).reshape(batch, length, 64)
        x = x + self.project(v)
        return x + self.ff(self.post(x))


class Designer(nn.Module):
    """A conditional flow over 9 optical measurements. Widths, serif heights
    and pressure ratios are separately supervised on the original, variable-length set.
    """

    def __init__(self):
        super().__init__()
        self.stroke = nn.Linear(56, 64)
        self.style = nn.Linear(41, 64)
        self.blocks = nn.ModuleList([Block(), Block()])
        self.local = nn.Sequential(nn.Linear(64, 64), nn.SiLU(), nn.Linear(64, 5))
        self.pool = nn.Sequential(
            nn.Linear(105, 96), nn.SiLU(), nn.Linear(96, 64), nn.SiLU()
        )
        self.mean = nn.Linear(64, 9)
        self.field = nn.Sequential(
            nn.Linear(74, 128),
            nn.SiLU(),
            nn.Linear(128, 128),
            nn.SiLU(),
            nn.Linear(128, 9),
        )

    def forward(self, x, rel, mask, cond):
        h = self.stroke(x) + self.style(cond)[:, None]
        for block in self.blocks:
            h = block(h, rel, mask)
        tokens = (h * mask[:, :, None]).sum(1) / mask.sum(1, keepdim=True)
        c = self.pool(torch.cat([tokens, cond], dim=-1))
        return c, self.mean(c), self.local(h)

    def velocity(self, c, mean, z, t):
        return mean + self.field(torch.cat([c, z - t * mean, t], dim=-1))

    def sample(self, c, mean, z, steps=8):
        # Midpoint integration. Zero initial noise gives a repeatable central draft.
        dt = 1 / steps
        for i in range(steps):
            t = z.new_full((len(z), 1), i * dt)
            v = self.velocity(c, mean, z, t)
            z = z + dt * self.velocity(c, mean, z + v * (dt / 2), t + dt / 2)
        return z


class Data:
    def __init__(self, path, device):
        with np.load(path) as data:
            self.train, self.val = [
                torch.tensor(np.flatnonzero(data["train"] == split), device=device)
                for split in (True, False)
            ]
            for key in ("x", "rel", "mask", "cond", "ids", "target", "bars", "keep"):
                setattr(self, key, torch.as_tensor(data[key], device=device))
        self.rel = self.rel.long()

    def features(self, idx):
        ids = self.ids[idx]
        return self.x[ids], self.rel[ids], self.mask[ids], self.cond[idx]


@torch.no_grad()
def validate(model, data, save_example=None):
    stats = []
    for idx in data.val.split(512):
        c, mean, local = model(*data.features(idx))
        z = model.sample(c, mean, torch.zeros_like(mean))
        if save_example:
            xs = data.features(idx)
            example = dict(
                zip(("x", "rel", "mask", "cond"), [a[0].tolist() for a in xs])
            )
            example.update(
                mean=mean[0].tolist(), flow=z[0].tolist(), local=local[0].tolist()
            )
            save_example.write_text(json.dumps(example))
            save_example = None
        y = data.target[idx]
        mask = data.keep[idx]
        mae = (z - y).abs()
        widths = ((local - data.bars[idx]).abs() * mask).sum((0, 1))
        stats.append(
            torch.cat([mae.sum(0), (mean - y).abs().sum(0), widths, mask.sum((0, 1))])
        )
    total = torch.stack(stats).sum(0)
    out = total[:18] / len(data.val)
    bars = total[18:23] / total[23:].clamp_min(1)
    return [round(x, 6) for x in torch.cat([out, bars]).tolist()]


def train(args):
    torch.manual_seed(args.seed)
    device = torch.device(args.device)
    if device.type == "cpu":
        torch.set_num_threads(6)
    args.out.mkdir(parents=True, exist_ok=True)
    print("Loading training split", flush=True)
    data = Data(args.root / "train.npz", device)
    model = Designer().to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.005)
    info = {
        "dataset": digest(args.root / "train.npz"),
        "seed": args.seed,
        "steps": args.steps,
        "batch": args.batch,
        "lr": args.lr,
        "torch": str(torch.__version__),
        "hip": torch.version.hip,
        "device": torch.cuda.get_device_name() if device.type == "cuda" else "CPU",
        "parameters": sum(p.numel() for p in model.parameters()),
        "n": len(data.train),
        "val": len(data.val),
    }
    print(info, flush=True)
    best = float("inf")
    log = []
    start = perf_counter()
    losses = torch.zeros(3, device=device)
    last = 0
    checkpoint = args.out / "resume.pt"
    if args.resume:
        state = torch.load(checkpoint, map_location="cpu", weights_only=True)
        if any(state["info"].get(k) != v for k, v in info.items()):
            raise ValueError("Checkpoint and training configuration differ")
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        torch.set_rng_state(state["rng"])
        if device.type == "cuda":
            torch.cuda.set_rng_state(state["gpu"], device)
        info, log, best = state["info"], state["log"], state["best"]
        last = log[-1]["step"]
        start -= log[-1]["seconds"]
    for step in range(last + 1, args.steps + 1):
        rate = min(step / 300, 1) * (
            0.55 + 0.45 * math.cos(math.pi * step / args.steps)
        )
        for group in optimizer.param_groups:
            group["lr"] = args.lr * rate
        idx = data.train[torch.randint(len(data.train), (args.batch,), device=device)]
        c, mean, local = model(*data.features(idx))
        y = data.target[idx]
        noise = torch.randn_like(y)
        t = torch.rand(len(idx), 1, device=device)
        z = noise + t * (y - noise)
        v = model.velocity(c, mean, z, t)
        flow_loss = F.mse_loss(v, y - noise)
        center_loss = F.smooth_l1_loss(mean, y, beta=0.55)
        keep = data.keep[idx]
        local_loss = (
            F.smooth_l1_loss(local, data.bars[idx], beta=0.48, reduction="none") * keep
        ).sum((0, 1))
        parts = local_loss / keep.sum((0, 1)).clamp_min(1)
        local_loss = 0.65 * parts[:2].mean() + 0.35 * parts[2:].mean()
        loss = flow_loss + 0.7 * center_loss + 0.35 * local_loss
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        losses += torch.stack((flow_loss, center_loss, local_loss)).detach()
        if step in (1, 50, 200) or step % args.eval_every == 0 or step == args.steps:
            errors = validate(model, data)
            # Fixed prior to looking at any test glyph. Give ink extra weight.
            score = (
                errors[0] * 3
                + sum(errors[:9])
                + 0.4 * sum(errors[18:20])
                + 0.15 * sum(errors[20:])
            )
            avg = (losses / (step - last)).tolist()
            record = {
                "step": step,
                "seconds": round(perf_counter() - start, 2),
                "score": round(score, 6),
                "losses": [round(x, 6) for x in avg],
                "mae": errors,
            }
            log.append(record)
            losses.zero_()
            last = step
            if not math.isfinite(score):
                raise ValueError("non-finite validation loss")
            if score < best:
                best = score
                info["best_step"] = step
                save_file(model.state_dict(), args.out / "optics.safetensors")
                validate(model, data, args.out / "example.json")
            if device.type == "cuda":
                info["peak_mib"] = round(torch.cuda.max_memory_allocated() / 2**20)
            (args.out / "log.json").write_text(
                json.dumps({"info": info, "log": log}, indent=2) + "\n"
            )
            temporary = checkpoint.with_suffix(".pt.tmp")
            torch.save(
                {
                    "info": info,
                    "model": model.state_dict(),
                    "optimizer": optimizer.state_dict(),
                    "log": log,
                    "best": best,
                    "rng": torch.get_rng_state(),
                    "gpu": torch.cuda.get_rng_state(device)
                    if device.type == "cuda"
                    else None,
                },
                temporary,
            )
            temporary.replace(checkpoint)
            print(record, flush=True)
    print(info, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=LAB)
    parser.add_argument("--out", type=Path, default=LAB / "model")
    parser.add_argument(
        "--device", default="cuda" if torch.cuda.is_available() else "cpu"
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Continue a local checkpoint with the same run configuration",
    )
    parser.add_argument("--seed", type=int, default=1214)
    parser.add_argument("--steps", type=int, default=16000)
    parser.add_argument("--eval-every", type=int, default=500)
    parser.add_argument("--batch", type=int, default=384)
    parser.add_argument("--lr", type=float, default=0.001)
    train(parser.parse_args())
