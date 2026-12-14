"""Train from scratch on ink and its measured typography. No font ID input."""

import argparse
import copy
from pathlib import Path
import json
import math
import time

import numpy as np
import torch
from PIL import Image

from blocks import ema_update, save_weights, seed_all
from cool import pace
from kana_data import SEQUENCE, QUERY, PANEL, read, positions, index
from kana_flow import KanaPress, objective, solve
from kana_rules import TypeRules, weights
from print_data import field
from sources import ROOT, hash_of


class Data:
    def __init__(self, root, device):
        folder = root / "kana"
        train = np.load(folder / "augment.npy")
        prop = np.load(folder / "measured.npy")
        self.variants, self.faces, self.letters = prop.shape[:3]
        assert train.shape[:3] == prop.shape[:3] and self.letters == len(SEQUENCE)
        self.ink = torch.from_numpy(train).to(device)
        self.values = torch.as_tensor(prop, dtype=torch.float32, device=device)
        self.rules = TypeRules.load(root)
        avg = train[0, ..., 0].reshape(self.faces, self.letters, 32, 4, 32, 4).mean((3, 5)) / 255.0
        self.mean = np.einsum("n,nijk->ijk", weights(PANEL["train"]), avg)
        self.device = device
        members = positions("val")
        self.val = np.stack([np.stack([field(im) for im in face]) for face in read(root)[members]])
        self.raw = np.load(folder / "properties.npy")[members]
        self.shots = json.loads((folder / "design.json").read_text())["orders"]["all"][:4]
        self.pred = self.rules.estimate(self.raw[:, index(self.shots)], self.shots, QUERY)[0]

    def sample(self, n):
        def draw(q):
            return torch.randint(q, (n,), device=self.device)

        v = draw(self.variants + 2).clamp(max=self.variants - 1)
        # 50% unaltered examples, 50% augmented.
        v = (v + 1) % self.variants
        y = draw(self.letters)
        j = draw(self.faces)
        return self.ink[v, j, y], y, self.values[v, j, y]

    def checks(self):
        checks = []
        r = np.random.default_rng(890014)
        for k in range(2):
            for i in range(6):
                ix = r.permutation(len(QUERY))[:24]
                ids = index(QUERY)[ix]
                batch = self.val[k, ids]
                checks.append(
                    (
                        torch.as_tensor(batch, device=self.device),
                        torch.as_tensor(ids, device=self.device),
                        torch.as_tensor(self.pred[k, ix], device=self.device, dtype=torch.float32),
                    )
                )
        return checks


@torch.inference_mode()
def validate(net, checks, device):
    rng = torch.Generator(device=device).manual_seed(90612)
    vals = []
    for x in checks:
        vals.append(float(objective(net, *x, False, rng)))
        pace(device)
    return np.array(vals).reshape(2, -1).mean(1)


def proof(ema, corpus, folder, step):
    col = np.arange(0, len(QUERY), 5)
    chosen = index(QUERY)[col]
    x = solve(
        ema,
        np.tile(chosen, 2),
        corpus.pred[:, col].reshape(-1, 26),
        np.arange(2 * len(chosen)) + 43019,
        10,
        1.0,
    )
    image = np.vstack([np.hstack(row) for row in x.reshape(2, len(chosen), 128, 128)])
    Image.fromarray(255 - image).save(folder / f"step-{step}.png")
    Image.fromarray(
        255 - np.vstack([np.hstack(row) for row in corpus.val[..., 0][:, chosen]])
    ).save(folder / "control.png")


def train(a):
    seed_all(a.seed)
    folder = a.out or a.root / "kana-flow"
    folder.mkdir(exist_ok=True, parents=True)
    device = a.device
    data = Data(a.root, device)
    net = KanaPress(a.d).to(device)
    net.start(data.rules, data.mean)
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    opt = torch.optim.AdamW(
        net.parameters(), lr=a.lr, betas=(0.9, 0.973), weight_decay=0.017, foreach=True
    )
    cfg = dict(
        d=a.d,
        seed=a.seed,
        lr=a.lr,
        steps=a.steps,
        batch=a.batch,
        params=sum(p.numel() for p in net.parameters()),
        rules=hash_of(a.root / "kana/rules.npz"),
        dataset=hash_of(a.root / "kana/augment.json"),
        sequence=SEQUENCE,
        val_seen=data.shots,
        device=device,
    )
    checks = data.checks()
    best = 99.0
    start = 0
    path = folder / "resume.pt"
    if a.resume and path.is_file():
        ckpt = torch.load(path, map_location="cpu", weights_only=True)
        if ckpt["config"] != cfg:
            raise ValueError("checkpoint has incompatible options")
        net.load_state_dict(ckpt["state"])
        ema.load_state_dict(ckpt["ema"])
        opt.load_state_dict(ckpt["optimizer"])
        torch.set_rng_state(ckpt["rng"])
        if device == "cuda":
            torch.cuda.set_rng_state(ckpt["gpu"])
        best = ckpt["best"]
        start = ckpt["step"]
        del ckpt
    print(cfg, "from", start, flush=True)
    (folder / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")
    total = 0.0
    count = 0
    now = time.monotonic()
    for step in range(start + 1, a.steps + 1):
        for group in opt.param_groups:
            group["lr"] = (
                a.lr
                * min(1.0, 0.03 + step / 510)
                * (0.14 + 0.86 * math.cos(0.5 * math.pi * step / a.steps) ** 2)
            )
        loss = objective(net, *data.sample(a.batch))
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        if step % 3 == 0:
            ema_update(ema, net, min(0.984, 1 - 5 / (step + 6)))
        total += float(loss.detach())
        count += 1
        pace(device)
        if step % 200 == 0 or step in (1, 25, a.steps):
            if not np.isfinite(total):
                raise ValueError("training loss is not finite")
            print(step, round(total / count, 6), round(time.monotonic() - now, 1), flush=True)
            total = count = 0
        if step % a.check == 0 or step == a.steps:
            scores = validate(ema, checks, device)
            val = float(scores.mean())
            row = dict(
                step=step,
                val=val,
                scores=scores.tolist(),
                peak_mib=torch.cuda.max_memory_allocated() // (1024 * 1024)
                if device == "cuda"
                else 0,
            )
            if val < best:
                best = val
                save_weights(ema, folder)
                (folder / "best.json").write_text(json.dumps(row))
            print(row, flush=True)
            with (folder / "history.jsonl").open("a") as stream:
                print(json.dumps(row), file=stream)
            tmp = path.with_suffix(".tmp")
            torch.save(
                dict(
                    config=cfg,
                    step=step,
                    best=best,
                    state=net.state_dict(),
                    ema=ema.state_dict(),
                    optimizer=opt.state_dict(),
                    rng=torch.get_rng_state(),
                    gpu=torch.cuda.get_rng_state() if device == "cuda" else None,
                ),
                tmp,
            )
            tmp.replace(path)
            if step % (a.check * 3) == 0 or step in (a.check, a.steps):
                proof(ema, data, folder, step)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument(
        "--device", choices=["cpu", "cuda"], default="cuda" if torch.cuda.is_available() else "cpu"
    )
    p.add_argument("--seed", type=int, default=183701)
    p.add_argument("--steps", type=int, default=38400)
    p.add_argument("--lr", type=float, default=0.00058)
    p.add_argument("--batch", type=int, default=24)
    p.add_argument("--d", type=int, default=56)
    p.add_argument("--check", type=int, default=800)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
