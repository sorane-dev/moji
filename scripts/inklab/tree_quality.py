"""Compare equally short decoder pilots under the validation protocol."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image

from sources import ROOT
from structure import spatial
from tree_inputs import Tables
from train_tree import Validation
from tree_model import ink, warp_grids, read_model


def properties(array, goal):
    a = array >= 128
    b = goal >= 128
    iou = (a & b).sum((1, 2)) / (a | b).sum((1, 2)).clip(min=1)
    topology = [spatial(p, q)["gap_error"] for p, q in zip(a, b, strict=True)]
    walk = np.sum(a[:, 1:] != a[:, :-1], (1, 2)) + np.sum(a[:, :, 1:] != a[:, :, :-1], (1, 2))
    isolated = []
    for p in a:
        n, labels, stats, _ = cv2.connectedComponentsWithStats(p.astype("uint8"), 8)
        isolated.append(int(np.sum(stats[1:, 4] < 7)))
    # Difference between mean coverage among the sixteen pixel phases.
    phases = array.reshape(-1, 32, 4, 32, 4).mean((1, 3)) / 255.0
    spread = np.std(phases, axis=(1, 2))
    row = dict(iou=iou, gap=topology, small=isolated, boundary=walk, phase=spread)
    return {k: round(float(np.mean(v)), 6) for k, v in row.items()}


@torch.inference_mode()
def compare(root, folders, limit):
    panels = Validation(root, Tables(root), limit)
    results = {}
    prints = {}
    for trial in folders:
        net, cfg = read_model(root, folder=trial)
        grid = warp_grids(net.bounds)
        stats = {}
        for name, (work, y) in panels.work.items():
            p = work.run(net, grid, 12)[work.index]
            x = (ink(p) * 255).round().byte().cpu().numpy().reshape(-1, 128, 128)
            t = y[..., 0].cpu().numpy().reshape(-1, 128, 128)
            if "truth" not in results:
                results["truth"] = {}
            results["truth"][name] = properties(t, t)
            stats[name] = properties(x, t)
            prints.setdefault(name, [np.hstack(t[1:21:2])]).append(np.hstack(x[1:21:2]))
        results[trial.name] = dict(
            step=cfg["selected"], decoder=cfg.get("decoder", "block"), **stats
        )
        print(trial.name, stats["direct"], stats["compose"], flush=True)
    folder = root / "tree-quality"
    folder.mkdir(exist_ok=True)
    (folder / "validation.json").write_text(json.dumps(results, indent=1) + "\n")
    for key, example in prints.items():
        Image.fromarray(255 - np.vstack(example)).save(folder / (key + ".png"))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--limit", type=int, default=64)
    p.add_argument("folders", nargs="+", type=Path)
    a = p.parse_args()
    compare(a.root, a.folders, a.limit)
