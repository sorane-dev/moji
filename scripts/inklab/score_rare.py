"""Few-shot transfer to transcription labels never used to train the sampler."""

import argparse
import json
from pathlib import Path
import numpy as np
import torch

from archive import ROOT, dataset
from kuzu import load_scribe
from recognize import make_reader
from score_kuzu import expand, make, measure, nearest, avg
from modes import shrink


def gather_signals(charts, k):
    """Cyclic windows distribute the same 12 references equally across trials."""
    n, m = charts.shape[:2]
    assert k <= m
    return np.mean([np.roll(charts, -j, axis=1) for j in range(k)], axis=0).reshape(n * m, 16, 16)


def run(a):
    output = a.root / ("rare-" + a.split)
    output.mkdir(parents=True, exist_ok=True)
    model, base = load_scribe(a.root / "modes", a.device)
    reader, cfg = make_reader(a.root / "kuzu-low-reader", a.device)
    support = np.load(a.root / "modes/support.npz")
    codes = support["codes"].tolist()
    assert cfg["classes"] == codes and not set(codes) & set(base["classes"])
    train = dataset(a.root, classes=codes)
    test = dataset(a.root, classes=codes, split=a.split)
    assert support["key"].item() == train["key"] == cfg["key"]
    assert not (set(test["b"]) & set(train["b"]))
    idx = support["idx"]
    charts = support["charts"]
    real_support = train["x"][idx.ravel()]
    assert np.allclose(shrink(real_support), charts.reshape(-1, 16, 16))
    n = idx.shape[1]
    labels = np.repeat(np.arange(len(codes)) + 1, n).reshape(-1, 1)
    assert np.array_equal(labels, train["y"][idx.ravel()])
    rng = np.random.default_rng(a.seed)
    common = [np.flatnonzero(test["y"][:, 0] == j + 1) for j in range(len(codes))]
    if not all(len(x) >= n for x in common):
        raise ValueError("split has labels with too few evaluation examples")
    selected = np.concatenate([rng.choice(x, n, replace=False) for x in common])
    assert np.array_equal(labels, test["y"][selected])
    block = {"real": test["x"][selected], "support": real_support}
    for k in a.shots:
        hints = gather_signals(charts, k)
        block["bicubic" + str(k)] = expand(hints)
        name = "sample" + str(k)
        # All embedding indices zero. The model does not know novel class IDs.
        block[name] = make(
            model,
            output,
            name,
            np.zeros_like(labels),
            a.guide,
            a.seed,
            a.steps,
            a.batch,
            a.reuse,
            hints,
        )
    res = dict(
        n=len(labels),
        per_class=n,
        classes=len(codes),
        all_labels=len(codes),
        all_real_n=len(test["x"]),
        guide=a.guide,
        split=a.split,
        source_key=test["key"],
        seed=a.seed,
        steps=a.steps,
        book_count=len(set(test["b"])),
    )
    measure(output, reader, codes, train, block, labels, res, selected)
    for name, img in block.items():
        values = np.stack(
            [
                nearest(q, b)[0]
                for q, b in zip(img.reshape(-1, n, 64, 64), real_support.reshape(-1, n, 64, 64))
            ]
        )
        res[name]["nearest_support"] = dict(
            avg=avg(values), max=avg(values.max()), exact=int((values == 1).sum())
        )
    (output / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
    print(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["test"], default="test")
    p.add_argument("--shots", type=int, nargs="+", default=[1, 4, 12])
    p.add_argument("--guide", type=float, default=1.65)
    p.add_argument("--steps", type=int, default=28)
    p.add_argument("--seed", type=int, default=650803)
    p.add_argument("--batch", type=int, default=80)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    run(p.parse_args())
