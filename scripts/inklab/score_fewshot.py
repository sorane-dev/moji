"""Role of low-resolution agreement, multimodal support and learned character codes."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from archive import ROOT, dataset
from fewshot import support_pool, plans
from kuzu import load_scribe
from score_kuzu import make, measure, avg, nearest
from recognize import make_reader
from score_rare import expand
from metrics import interval

# Only the adapted variants estimate a new embedding from 12 examples. Only the
# designated comparison groups have access to the adapted character embedding.
METHODS = {
    "single": ("one", False, 0.0),
    "adherence": ("one", False, 1.0),
    "average": ("mean", False, 0.0),
    "near": ("neighborhood", False, 0.0),
    "near_dc": ("neighborhood", False, 0.8),
    "token": ("mean", True, 0.0),
    "blank": ("blank", True, 0.0),
    "mixed": ("neighborhood", True, 0.0),
    "projected": ("neighborhood", True, 0.8),
    "central": ("central", True, 0.8),
}


def run(a):
    job = "holdout" if a.holdout else "few"
    suffix = "-pilot" if a.limit else "-test"
    dest = a.out or a.root / (job + suffix)
    dest.mkdir(parents=True, exist_ok=True)
    allcodes, x, charts, train, ref = support_pool(a.root, a.holdout)
    m, cfg = load_scribe(a.root / "modes", a.device)
    reader, meta = make_reader(
        a.root / ("holdout-reader" if a.holdout else "kuzu-low-reader"), a.device
    )
    assert meta["classes"] == allcodes.tolist() and set(cfg["classes"]).isdisjoint(allcodes)
    test = dataset(a.root, classes=allcodes.tolist(), split="test")
    assert not set(test["b"]) & set(train["b"])
    n = a.each
    draws = (
        range(len(allcodes))
        if not a.limit
        else np.linspace(0, len(allcodes) - 1, a.limit, dtype=int)
    )
    cls = np.array(list(draws), int)
    labels = np.repeat(cls + 1, n)[:, None]
    rng = np.random.default_rng(a.seed)
    select = np.concatenate(
        [rng.choice(np.flatnonzero(test["y"][:, 0] == j + 1), n, replace=False) for j in cls]
    )
    assert np.array_equal(labels, test["y"][select])
    chosen = charts[cls]
    hints = plans(chosen, n, "one").reshape(-1, 16, 16)
    block = dict(
        real=test["x"][select], support=x[cls, :n].reshape(-1, 64, 64), bicubic=expand(hints)
    )
    token = None
    if any(METHODS[k][1] for k in a.methods):
        weights = np.load(a.root / "modes" / ("holdout-tokens.npz" if a.holdout else "tokens.npz"))
        assert np.array_equal(weights["codes"], allcodes)
        token = np.repeat(weights["estimate"][cls], n, 0)
    for name in a.methods:
        mode, adapted, gain = METHODS[name]
        signal = (
            plans(chosen, n, mode).reshape(-1, 16, 16) if mode != "blank" else np.zeros_like(hints)
        )
        block[name] = make(
            m,
            dest,
            name,
            np.zeros_like(labels),
            a.guide,
            a.seed,
            a.steps,
            a.batch,
            a.reuse,
            charts=signal,
            embedding=token if adapted else None,
            consistency=gain,
        )
        from score_kuzu import accuracy, equal

        ok, rank, _ = accuracy(reader, block[name], labels)
        print("first pass", name, avg(ok), avg(equal(block[name], n)), flush=True)
    res = dict(
        n=len(labels),
        per_class=n,
        classes=len(cls),
        all_labels=len(allcodes),
        split="test",
        source_key=test["key"],
        seed=a.seed,
        steps=a.steps,
        book_count=len(set(test["b"])),
        guide=a.guide,
    )
    measure(dest, reader, allcodes.tolist(), train, block, labels, res, select)
    with np.load(dest / "audit.npz") as table:
        for name, imgs in block.items():
            scores = np.stack(
                [
                    nearest(ink, examples)[0]
                    for ink, examples in zip(imgs.reshape(-1, n, 64, 64), x[cls], strict=True)
                ]
            )
            res[name]["support_iou"] = dict(
                avg=avg(scores), max=avg(scores.max()), exact=int((scores == 1).sum())
            )
            if "single" in block:
                paired = table[name + "_top"].reshape(-1, n).mean(1) - table["single_top"].reshape(
                    -1, n
                ).mean(1)
                res[name]["difference_over_single"] = dict(delta=avg(paired), ci95=interval(paired))
    (dest / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
    print(dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--holdout", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--each", type=int, default=8)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--steps", type=int, default=20)
    p.add_argument("--batch", type=int, default=64)
    p.add_argument("--seed", type=int, default=535801)
    p.add_argument("--guide", type=float, default=1.65)
    p.add_argument("--methods", choices=list(METHODS), nargs="+", default=list(METHODS))
    p.add_argument("--reuse", action="store_true")
    a = p.parse_args()
    if not 2 <= a.each <= (8 if a.holdout else 12):
        p.error("invalid trial count")
    run(a)
