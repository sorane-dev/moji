"""Learn whether two strokes share a connected ink region across type families."""

import argparse
import json
import math
import subprocess
from pathlib import Path

import numpy as np
import torch
from prepare import EXE, HERE, LAB
from safetensors.torch import save_file
from torch import nn
from torch.nn import functional as F


def extract(root):
    fonts = json.loads((root / "split.json").read_text())["fonts"]
    paths = [
        root / "sources/fonts" / f
        for f in json.loads((HERE / "fonts.json").read_text())
        if f.endswith((".ttf", ".ttc")) and fonts[Path(f).stem] != "held-out"
    ]
    chars = root / "learn.txt"
    chars.write_text((root / "train.txt").read_text() + (root / "val.txt").read_text())
    subprocess.run(
        [
            EXE,
            "links",
            "--dict",
            root / "dictionary.json",
            "--out",
            root / "connections",
            "--chars",
            chars,
            *paths,
        ],
        check=True,
    )


def build(root, device):
    samples = root / "connections"
    train = set((root / "train.txt").read_text())
    valid = set((root / "val.txt").read_text())
    index = {}
    features = []
    first, second, mask = [], [], []
    for line in (samples / "links.jsonl").open():
        c, records = json.loads(line)
        assert c in train or c in valid
        index[c] = len(index)
        first.extend((index[c], r["i"]) for r in records)
        second.extend((index[c], r["j"]) for r in records)
        features.append(
            np.asarray([r["features"] for r in records], np.float32).reshape(-1, 88)
        )
        mask.extend([c in train] * len(records))
    mask = np.asarray(mask)
    x = np.concatenate(features)
    i, j = np.asarray(first).T, np.asarray(second).T
    n = 1 + max(i[1].max(), j[1].max())
    style, links, y, split = [], [], [], []
    faces = json.loads((root / "split.json").read_text())["fonts"]
    for face in sorted(faces):
        if faces[face] == "held-out":
            continue
        with (samples / f"{face}.jsonl").open() as f:
            ids = np.zeros((len(index), n), np.int32)
            style.append(json.loads(next(f)))
            for line in f:
                c, labels = json.loads(line)
                ids[index[c], : min(n, len(labels))] = labels[:n]
        a, b = ids[tuple(i)], ids[tuple(j)]
        keep = (a > 0) & (b > 0)
        row = np.flatnonzero(keep)
        links.append(np.stack((row, np.full_like(row, len(style) - 1)), axis=-1))
        y.append((a == b)[keep].astype(np.float32))
        split.append(mask[keep])
    ids = torch.as_tensor(np.concatenate(links), device=device)
    # All supervision is pairwise. A font's arbitrary region IDs never leave the loader.
    x = torch.as_tensor(x, device=device)[ids[:, 0]]
    style = torch.tensor(style, device=device)[ids[:, 1]]
    x = torch.cat([x, style], dim=1)
    y = torch.as_tensor(np.concatenate(y), device=device)
    training = np.concatenate(split)
    train, val = [
        torch.tensor(np.flatnonzero(training == flag), device=device)
        for flag in (True, False)
    ]
    return x, y, train, val


def run(args):
    if not args.reuse:
        extract(args.root)
    args.out.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(9081)
    if args.device == "cpu":
        torch.set_num_threads(6)
    x, y, train, val = build(args.root, args.device)
    net = nn.Sequential(
        nn.Linear(96, 96), nn.SiLU(), nn.Linear(96, 64), nn.SiLU(), nn.Linear(64, 1)
    ).to(args.device)
    optimizer = torch.optim.AdamW(net.parameters(), weight_decay=0.004)
    best = math.inf
    meta = {
        "seed": 9081,
        "steps": args.steps,
        "batch": args.batch,
        "parameters": sum(p.numel() for p in net.parameters()),
        "train": len(train),
        "val": len(val),
        "same_rate": y[val].mean().item(),
        "distance_accuracy": ((x[val, 65] < 0.4) == (y[val] > 0)).float().mean().item(),
    }
    print(meta, flush=True)
    for step in range(1, args.steps + 1):
        optimizer.param_groups[0]["lr"] = 0.0015 * (
            1.09 + math.cos(math.pi * step / args.steps)
        )
        idx = train[torch.randint(len(train), (args.batch,), device=args.device)]
        logits = net(x[idx]).squeeze(-1)
        loss = F.binary_cross_entropy_with_logits(logits, y[idx])
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
        if step % 500 == 0 or step == args.steps:
            with torch.no_grad():
                z = torch.cat([net(x[ix]).squeeze(-1) for ix in val.split(8192)])
                score = F.binary_cross_entropy_with_logits(z, y[val]).item()
                accuracy = ((z > 0) == (y[val] > 0)).float().mean().item()
                if score < best:
                    save_file(net.state_dict(), args.out / "links.safetensors")
                    best = score
                    meta.update(
                        best_step=step, validation_loss=score, accuracy=accuracy
                    )
                if step % 2000 == 0:
                    print(step, score, accuracy, flush=True)
    meta["peak_mib"] = (
        round(torch.cuda.max_memory_allocated() / 1048576)
        if args.device == "cuda"
        else None
    )
    (args.out / "links.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(meta)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=LAB)
    p.add_argument("--out", type=Path, default=LAB / "model")
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--steps", type=int, default=12000)
    p.add_argument("--batch", type=int, default=4096)
    p.add_argument(
        "--reuse", action="store_true", help="Read previously extracted training links"
    )
    run(p.parse_args())
