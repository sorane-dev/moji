"""Evaluate synthesis with fixed single-character priors and a learned join."""

import argparse
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image
import torch

from archive import ROOT, dataset
from pair_modes import JoinBank
from kuzu import load_scribe
from recognize import make_reader
from score_kuzu import make
from score_joining import statistics, paired
from seam_flow import Consensus, paired_charts


def run(a):
    root = a.root
    folder = a.out or root / ("seam-flow-" + a.split)
    folder.mkdir(parents=True, exist_ok=True)
    t = time.monotonic()
    pair, cfg = load_scribe(root / "joining", a.device)
    one, other = load_scribe(root / "modes", a.device)
    reader, r = make_reader(root / "kuzu-reader", a.device)
    assert cfg["classes"] == other["classes"] == r["classes"]
    bank = JoinBank(root / "joining")
    guide = 1.65
    seed = 416500
    events = {}
    if a.split == "val":
        val = dataset(root, True, "val-novel", cfg["classes"])
        test = set(map(tuple, dataset(root, True, "test-novel", cfg["classes"])["y"]))
        j = [i for i, row in enumerate(val["y"]) if tuple(row) not in test]
        seed = 478631
        ix = np.random.default_rng(seed).permutation(j)[: a.limit or None]
        y = val["y"][ix]
    else:
        with np.load(root / "joining-test/test-novel-audit.npz") as z:
            ix = z["indices"]
            y = z["ys"]
            for m in ["projected", "separate", "natural", "real"]:
                events[m] = (z[m + "_top"].all(1), z[m + "_bridges"][:, 0])
    summary = dict(
        seed=seed,
        guide=guide,
        split=a.split,
        n=len(y),
        steps=a.steps,
        types=len(np.unique(y, axis=0)),
        results={},
    )
    print(summary, flush=True)
    stats = dict(ys=y, indices=ix)
    plan, signal, ids = paired_charts(bank, y, range(seed, seed + len(y)))
    stats.update(contact=signal, modes=ids)
    images = {}
    for mode in a.methods:
        if mode in ("independent", "joint"):
            model = Consensus(one, pair, *(2 * ([-12.0] if mode == "independent" else [75.0])))
        else:
            width, off = map(int, mode.split("-"))
            model = Consensus(one, pair, width, off)
        img = make(
            model,
            folder,
            mode,
            y,
            guide,
            seed,
            a.steps,
            a.batch,
            a.reuse,
            charts=plan,
            contact=signal,
        )
        result, top, cross = statistics(reader, y, img)
        stats[mode + "_top"] = top
        stats[mode + "_bridges"] = cross
        ok = top.all(1)
        yes = cross[:, 0]
        result["on"] = float(yes[signal == 2].mean()) if np.any(signal == 2) else None
        result["off"] = float(yes[signal == 1].mean()) if np.any(signal == 1) else None
        result["conditioned_both"] = float(((yes == (signal == 2)) & ok).mean())
        for name, (old, hit) in events.items():
            result["vs_" + name] = dict(
                both=paired(y, ok * 1.0 - old),
                bridge=paired(y, yes * 1.0 - hit),
                both_bridge=paired(y, (ok & yes) * 1.0 - (old & hit)),
            )
        images[mode] = img
        summary["results"][mode] = result
        print(
            mode,
            {k: v for k, v in result.items() if not k.startswith("vs_")},
            "seconds",
            round(time.monotonic() - t, 1),
            flush=True,
        )
        np.savez(folder / "audit.npz", **stats)
        (folder / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    out = np.vstack([np.hstack(x[:16]) for x in images.values()])
    Image.fromarray(255 - out).save(folder / "same-seed.png")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--steps", type=int, default=28)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument(
        "--methods", nargs="+", default=["independent", "8-4", "12-5", "16-6", "20-7", "joint"]
    )
    p.add_argument("--reuse", action="store_true")
    a = p.parse_args()
    if a.split == "test" and a.limit:
        p.error("--limit applies only to validation")
    run(a)
