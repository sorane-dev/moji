"""Learn space allocation for ⿰ and ⿱, grouping identical IDS across splits."""

import argparse
import json
import math
import subprocess
from hashlib import sha256
from pathlib import Path

import numpy as np
import torch
from prepare import EXE, LAB, PROBES, ROOT
from safetensors.torch import load_file, save_file
from torch import nn
from torch.nn import functional as F


def partition(rows, root):
    withheld = set(
        (root / "test.txt").read_text() + (root / "val.txt").read_text() + PROBES
    )
    forced = {ids for ch, ids, *_ in rows if ch in withheld}
    assignment = []
    for _, ids, *_ in rows:
        value = int(sha256(("layout1/" + ids).encode()).hexdigest()[:8], 16) % 10
        assignment.append(2 if ids in forced or value == 0 else 1 if value == 1 else 0)
    return np.asarray(assignment)


def train(args):
    root, device, out = args.root, args.device, args.out
    out.mkdir(parents=True, exist_ok=True)
    pairs = root / "pairs.jsonl"
    subprocess.run(
        [EXE, "pairs", "--dict", root / "dictionary.json", "--out", pairs], check=True
    )
    rows = [json.loads(line) for line in pairs.open()]
    parts = partition(rows, root)
    train, val, test = [
        torch.tensor(np.flatnonzero(parts == split), device=device)
        for split in range(3)
    ]
    x, bases, edges = [
        torch.tensor(np.asarray([r[k] for r in rows], np.float32), device=device)
        for k in (2, 3, 4)
    ]
    torch.manual_seed(1214)
    if device == "cpu":
        torch.set_num_threads(4)
    net = nn.Sequential(
        nn.Linear(33, 64), nn.SiLU(), nn.Linear(64, 64), nn.SiLU(), nn.Linear(64, 8)
    ).to(device)
    y = (edges - bases) / 20
    optimizer = torch.optim.AdamW(net.parameters(), weight_decay=0.01)
    best = math.inf
    path = out / "layout.safetensors"
    for step in range(1, args.steps + 1):
        optimizer.param_groups[0]["lr"] = 0.0016 * (
            1.1 + math.cos(math.pi * step / args.steps)
        )
        idx = train[torch.randint(len(train), (512,), device=device)]
        pred = net(x[idx])
        loss = F.smooth_l1_loss(pred, y[idx], beta=0.16)
        # Preserve the interval (or interlock) between adjacent components.
        loss += 0.22 * F.smooth_l1_loss(
            pred[:, 4] - pred[:, 1], y[idx, 4] - y[idx, 1], beta=0.22
        )
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
        if step % 250 == 0 or step == args.steps:
            with torch.no_grad():
                score = (net(x[val]) - y[val]).abs().mean().item() * 20
                if score < best:
                    save_file(net.state_dict(), path)
                    best, best_step = score, step
    net.load_state_dict(load_file(path))
    summary = {
        "seed": 1214,
        "steps": args.steps,
        "best_step": best_step,
        "train": len(train),
        "val": len(val),
        "test": len(test),
        "sha256": sha256(path.read_bytes()).hexdigest(),
    }
    with torch.no_grad():
        for label, which in (("lr", 0), ("tb", 1)):
            idx = test[x[test, 0] == which]
            actual = edges[idx]
            nominal = bases[idx]
            predicted = (nominal + net(x[idx]) * 20).clamp(11, 189)
            stats = {"n": len(idx)}
            for method, output in (("positional", nominal), ("model", predicted)):
                error = output - actual
                stats[method] = {
                    "edge_mae": error.abs().mean().item(),
                    "interval_mae": (error[:, 4] - error[:, 1]).abs().mean().item(),
                }
            summary[label] = stats
    path.chmod(0o644)
    (out / "layout.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=LAB)
    parser.add_argument("--out", type=Path, default=ROOT / "presets/type-lab")
    parser.add_argument(
        "--device", default="cuda" if torch.cuda.is_available() else "cpu"
    )
    parser.add_argument("--steps", type=int, default=6500)
    train(parser.parse_args())
