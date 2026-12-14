"""Train a full-block flow from scratch using one-, two- and three-character type."""

import argparse
import copy
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image
import torch

from blocks import seed_all, ema_update, save_weights
from cool import pace
from kuzu import Scribe, loss, sample
from sorts import Fount, INK_STATS, training, prepare, bodycode
from sorts_data import ROOT, data, lookup


def distribution(y, b):
    _, ix, freq = np.unique(
        np.column_stack((y, b)), axis=0, return_counts=True, return_inverse=True
    )
    # Balance rare words without ignoring their frequency of use.
    w = (freq[ix].reshape(-1).astype(float) ** -0.47) * np.where(b == 2, 1.0, 2.6)
    return w / w.sum()


@torch.no_grad()
def validate(model, checks, batch, device):
    g = torch.Generator(device=device).manual_seed(416413)
    scores = []
    for x, y, b, hint in checks:
        out = []
        for i in range(0, len(x), batch):
            s = slice(i, i + batch)
            out.append(float(loss(model, x[s], y[s], b[s], False, g, hint[s])))
            pace(device)
        scores.append(float(np.mean(out)))
    return scores


@torch.no_grad()
def preview(model, book, path):
    blocks = []
    for word, jibo, length in [
        ("より", "", 2),
        ("いひ", "", 2),
        ("なし", "", 2),
        ("あらん", "", 3),
        ("あらん", "", 2),
    ]:
        y, h = book.select(word, jibo, length)
        y = np.tile(y, (3, 1))
        b = np.full(len(y), h - len(word) + 2)
        ink = sample(model, y, b, [1, 2, 3], steps=12, guide=1.6, charts=book.plan(y, b))
        im = Image.fromarray(
            (255 - 255 * ink.transpose(1, 0, 2).reshape(len(word) * 64, -1)).astype("uint8")
        ).resize((192, length * 64), Image.Resampling.LANCZOS)
        block = Image.new("L", (194, 192), 235)
        block.paste(im, (1, 0))
        blocks.append(block)
    out = Image.new("L", (sum(im.width for im in blocks), 192), 255)
    for i, im in enumerate(blocks):
        out.paste(im, (im.width * i, 0))
    out.save(path)


def train(a):
    seed_all(a.seed)
    device = a.device
    folder = a.out or a.root / "sorts"
    folder.mkdir(parents=True, exist_ok=True)
    db = lookup(a.root, True)
    hints = prepare(a.root, folder)
    book = Fount(folder)
    book.export_index(folder / "options.json")
    assert book.classes == db["classes"]
    model = Scribe(len(book.classes), 3, d=a.d, planned=True, positions=True).to(device)
    model.ink_stats = INK_STATS
    ema = copy.deepcopy(model).eval().requires_grad_(False)
    opt = torch.optim.AdamW(
        model.parameters(), lr=a.lr, betas=(0.9, 0.97), weight_decay=0.018, foreach=True
    )
    config = dict(
        classes=book.classes,
        books=["compressed", "regular", "extended"],
        ink_stats=list(INK_STATS),
        planned=True,
        positions=True,
        d=a.d,
        seed=a.seed,
        params=sum(p.numel() for p in model.parameters()),
        split=db["index_sha256"],
        batch=a.batch,
        lr=a.lr,
        steps=a.steps,
        weights="random",
        device=device,
    )
    rng = np.random.default_rng(a.seed)

    def tensor(x):
        return torch.as_tensor(x, device=device)

    batch = {}
    checks = []
    schedule = rng.choice([1, 2, 3], size=a.steps, p=[0.37, 0.405, 0.225])
    for n, x, y, ix, b in training(a.root):
        size = max(2, int(a.batch / n))
        ids = rng.choice(len(y), (int((schedule == n).sum()), size), p=distribution(y, b))
        batch[n] = (tensor(x), tensor(y), tensor(b), tensor(hints.pop(n)), tensor(ids))
        if n > 1:
            vx, vy, _, height = data(a.root, n, "val", True)
            b = bodycode(height, n)
            s = rng.permutation(len(vy))[: min(672, len(vy))]
            checks.append(tuple(map(tensor, [vx[s], vy[s], b[s], book.plan(vy[s], b[s])])))
    start = 0
    best = float("inf")
    ck = folder / "resume.pt"
    if a.resume and ck.is_file():
        prev = torch.load(ck, map_location="cpu", weights_only=True)
        if prev["config"] != config:
            raise ValueError("checkpoint needs matching dataset and run configuration")
        model.load_state_dict(prev["model"])
        ema.load_state_dict(prev["ema"])
        opt.load_state_dict(prev["opt"])
        best = prev["best"]
        torch.set_rng_state(prev["cpu"])
        if device == "cuda":
            torch.cuda.set_rng_state(prev["gpu"])
        start = prev["step"]
    (folder / "config.json").write_text(json.dumps(config, indent=1, ensure_ascii=False) + "\n")
    j = np.bincount(schedule[:start], minlength=4)
    t0 = time.monotonic()
    print(
        config["params"],
        "parameters",
        device,
        "resume",
        start,
        "batches",
        np.bincount(schedule),
        flush=True,
    )
    total = torch.zeros((), device=device)
    num = 0
    for i in range(start + 1, a.steps + 1):
        n = schedule[i - 1]
        x, y, b, hints, indices = batch[n]
        ix = indices[j[n]]
        j[n] += 1
        lr = float(
            a.lr
            * min(1, i / min(600, 1 + a.steps // 8))
            * (0.16 + 0.84 * np.cos(np.pi * 0.5 * i / a.steps) ** 2)
        )
        for group in opt.param_groups:
            group["lr"] = lr
        opt.zero_grad(set_to_none=True)
        err = loss(model, x[ix], y[ix], b[ix], chart=hints[ix])
        err.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if i % 4 == 0 or i < 12:
            ema_update(ema, model, min(0.995, 1 - 4 / (i + 4) ** 0.86))
        pace(device)
        total += err.detach()
        num += 1
        report = i % a.check == 0 or i == a.steps
        if report or i in (1, 10, 50) or i % 200 == 0:
            value = float(total / num)
            if not np.isfinite(value):
                raise ValueError("training diverged")
            print(
                i, "loss", round(value, 6), "elapsed", round(time.monotonic() - t0, 1), flush=True
            )
            num = 0
            total.zero_()
        if report:
            scores = validate(ema, checks, max(4, a.batch // 2), device)
            result = dict(
                step=i,
                validation=float(np.mean(scores)),
                lengths=scores,
                train=value,
                peak_mib=round(torch.cuda.max_memory_allocated() / 2**20)
                if device == "cuda"
                else 0,
            )
            print(result, flush=True)
            with (folder / "history.jsonl").open("a") as f:
                print(json.dumps(result), file=f)
            if result["validation"] < best:
                best = result["validation"]
                save_weights(ema, folder)
                (folder / "best.json").write_text(json.dumps(result))
            tmp = folder / "resume.tmp"
            torch.save(
                dict(
                    step=i,
                    config=config,
                    model=model.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                    cpu=torch.get_rng_state(),
                    gpu=torch.cuda.get_rng_state() if device == "cuda" else None,
                    best=best,
                ),
                tmp,
            )
            tmp.replace(ck)
            if i % (a.check * 3) == 0 or i == a.steps:
                preview(ema, book, folder / f"step-{i}.png")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--d", type=int, default=64)
    p.add_argument("--batch", type=int, default=72)
    p.add_argument("--steps", type=int, default=28800)
    p.add_argument("--check", type=int, default=800)
    p.add_argument("--seed", type=int, default=44633)
    p.add_argument("--lr", type=float, default=0.00042)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
