"""Fine tune the pair flow on uninterrupted rows of variable-length letters."""

import argparse
import copy
import json
from pathlib import Path
import math
import time
import numpy as np
import torch

from archive import ROOT
from blocks import seed_all, save_weights, ema_update
from cool import pace
from kuzu import load_scribe
from columns import rows, open_split
from column_bank import load
from column_ink import Line, velocity
from sources import hash_of


class Corpus:
    def __init__(self, root, split, device, spelled=False, omit=0.0):
        def arr(x, dtype=None):
            return torch.as_tensor(x, device=device, dtype=dtype)

        if spelled:
            from linked_bank import linked

            data = linked(root, split)
            self.original = arr(data["original"], torch.long)
            self.before = arr(data["before"], torch.long)
        else:
            data = load(root, split)
        self.spelled = spelled
        self.omit = omit
        home = root / ("linked-bank" if spelled else "column-bank")
        self.valid = split != "train"
        self.ids = {n: rows(data, n, self.valid) for n in range(2, 9)}
        self.b = arr(data["b"], torch.long)
        self.y = arr(data["y"], torch.long)
        self.t = arr(data["tags"], torch.long)
        base = open_split(root, split)
        assert np.array_equal(data["id"], base["id"])
        self.x = arr(base["x"])
        with np.load(home / "bank.npz") as z:
            self.count = arr(z["count"])
            self.avg = arr(z["avg"])
        if not self.valid:
            self.total = arr(np.load(home / "total.npy"))
        self.device = device

    def batch(self, start, n):
        pos = start[:, None] + torch.arange(n, device=self.device)[None]
        x = self.x[pos]
        y = self.y[pos]
        tags = self.t[pos]
        b = self.b[start]
        if self.spelled and not self.valid:
            missing = torch.rand(y.shape, device=self.device) < self.omit
            y = torch.where(missing, self.original[pos], y)
            tags[:, :, 1] = torch.where(missing, self.before[pos], tags[:, :, 1])
        tags[:, -1, 0] = -1
        g = tags[:, :, 1]
        if self.valid:
            # Denoising validation observes the matched cluster and the
            # measurements. In the synthesis benchmark all are generated.
            hint = self.avg[y, g]
        else:
            own = x.reshape(-1, n, 16, 4, 16, 4).float().mean((3, 5)) / 255
            count = self.count[y, g].float()[:, :, None, None]
            hint = (self.total[y, g] - own) / (count - 1.0).clamp(min=1.0)
            hint = hint * (count > 1.0)
        return (x.reshape(-1, 64 * n, 64), y, b, tags, hint.reshape(-1, 16 * n, 16))


@torch.inference_mode()
def validate(model, checks, device):
    rng = torch.Generator(device=device).manual_seed(181709)
    res = []
    for series in checks:
        vals = []
        for batch in series:
            vals.append(float(velocity(model, *batch, drop=False, generator=rng)))
            pace(device)
        res.append(float(np.mean(vals)))
    return res


def train(a):
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    device = a.device
    extra = getattr(a, "linked", False)
    folder = a.out or a.root / ("linked-ink" if extra else "column-ink")
    folder.mkdir(parents=True, exist_ok=True)
    db = json.loads((a.root / "column-bank/config.json").read_text())
    if extra:
        from linked_model import setup

        net, source = setup(a.root, device)
    else:
        previous, source = load_scribe(a.root / "joining", device)
        assert source["classes"] == db["classes"] and source["books"] == db["books"]
        net = Line(len(db["classes"]), len(db["books"]), source["d"]).to(device)
        miss, unexpected = net.load_state_dict(previous.state_dict(), strict=False)
        assert not unexpected and set(miss) == {
            "neighbor.weight",
            "pitch.0.weight",
            "pitch.2.weight",
        }
        del previous
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    opt = torch.optim.AdamW(
        net.parameters(), lr=a.lr, betas=(0.9, 0.97), weight_decay=0.018, foreach=True
    )
    cfg = {k: source[k] for k in ("books", "train_books", "classes", "d")}
    cfg.update(
        seed=a.seed,
        lr=a.lr,
        steps=a.steps,
        batch=a.batch,
        bank=db["bank"],
        source=source["source"] if extra else hash_of(a.root / "joining/model.safetensors"),
        params=sum(v.numel() for v in net.parameters()),
        device=device,
    )
    if extra:
        cfg.update(source, omit=a.omit, samples=a.samples, check=a.check)
    lengths = np.arange(2, 9, dtype=int)
    schedule = rng.choice(lengths, a.steps, p=[0.14, 0.20, 0.21, 0.16, 0.12, 0.09, 0.08])
    train = Corpus(a.root, "train", device, extra, a.omit if extra else 0.0)
    plans = {}
    for n in lengths:
        size = max(2, a.batch // n)
        indices = rng.choice(train.ids[n], (int((schedule == n).sum()), size))
        plans[n] = torch.as_tensor(indices, device=device, dtype=torch.long)
    valid = Corpus(a.root, "val", device, extra)
    checks = []
    for n in [3, 4, 6, 8]:
        size = max(2, a.batch // n)
        ix = rng.choice(valid.ids[n], (a.samples, size), replace=False)
        checks.append(
            [valid.batch(v, n) for v in torch.as_tensor(ix, device=device, dtype=torch.long)]
        )
    del valid
    start = 0
    best = 99.0
    path = folder / "resume.pt"
    if path.is_file() and a.resume:
        saved = torch.load(path, map_location="cpu", weights_only=True)
        if cfg != saved["cfg"]:
            raise ValueError("training parameters changed")
        start = saved["step"]
        net.load_state_dict(saved["model"])
        ema.load_state_dict(saved["ema"])
        opt.load_state_dict(saved["opt"])
        torch.set_rng_state(saved["rng"])
        if device == "cuda":
            torch.cuda.set_rng_state(saved["gpu"])
        best = saved["best"]
    (folder / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    count = np.bincount(schedule[:start], minlength=9)
    print("resume", start, "params", cfg["params"], "schedule", np.bincount(schedule), flush=True)
    t = time.monotonic()
    total = 0
    num = 0
    for step in range(start + 1, a.steps + 1):
        n = int(schedule[step - 1])
        batch = train.batch(plans[n][count[n]], n)
        count[n] += 1
        for group in opt.param_groups:
            group["lr"] = (
                a.lr
                * min(1, step / 360)
                * (0.17 + 0.83 * math.cos(step * math.pi * 0.5 / a.steps) ** 2)
            )
        objective = velocity(net, *batch)
        opt.zero_grad(set_to_none=True)
        objective.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        if step % 3 == 0:
            ema_update(ema, net, min(0.982, 1 - 5 / (step + 6)))
        total += float(objective.detach())
        num += 1
        pace(device)
        if step % 200 == 0 or step in (1, 25) or step == a.steps:
            if not np.isfinite(total):
                raise ValueError("training diverged")
            print(
                step,
                "loss",
                round(total / num, 6),
                "elapsed",
                round(time.monotonic() - t, 1),
                flush=True,
            )
            total = num = 0
        if step % a.check == 0 or step == a.steps:
            scores = validate(ema, checks, device)
            event = dict(
                step=step,
                validation=float(np.mean(scores)),
                lengths=scores,
                peak_mib=torch.cuda.max_memory_allocated() // (1 << 20) if device == "cuda" else 0,
            )
            if event["validation"] < best:
                best = event["validation"]
                save_weights(ema, folder)
                (folder / "best.json").write_text(json.dumps(event))
            with (folder / "history.jsonl").open("a") as out:
                print(json.dumps(event), file=out)
            print(event, flush=True)
            tmp = path.with_suffix(".tmp")
            torch.save(
                dict(
                    cfg=cfg,
                    step=step,
                    rng=torch.get_rng_state(),
                    gpu=torch.cuda.get_rng_state() if device == "cuda" else None,
                    model=net.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                    best=best,
                ),
                tmp,
            )
            tmp.replace(path)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument(
        "--device", choices=["cpu", "cuda"], default="cuda" if torch.cuda.is_available() else "cpu"
    )
    p.add_argument("--seed", type=int, default=181481)
    p.add_argument("--steps", type=int, default=28800)
    p.add_argument("--lr", type=float, default=0.000225)
    p.add_argument("--batch", type=int, default=72)
    p.add_argument("--check", type=int, default=600)
    p.add_argument("--samples", type=int, default=10)
    p.add_argument(
        "--linked", action="store_true", help="condition the common column on annotated forms"
    )
    p.add_argument("--omit", type=float, default=0.19)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
