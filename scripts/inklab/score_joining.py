"""Synthesis with independent per-position references and optional strip crossing.

Reuse the evaluation examples, seeds, sampler and reader of score_kuzu.
The generated pair is always sampled as one joint state except 'apart' and
'separate'. No strokes are drawn by hand or appended across a gap.
"""

import argparse
import json
from pathlib import Path
import numpy as np
import torch

from archive import ROOT, dataset
from kuzu import load_scribe
from metrics import interval
from modes import Bank
from pair_modes import JoinBank
from recognize import make_reader
from score_kuzu import make, accuracy, bridge, avg, expand


def plans(bank, y, seed, value=None):
    triples = [bank.lookup(v, seed + i, contact=value) for i, v in enumerate(y)]
    return tuple(np.asarray(u) for u in zip(*triples))


def paired(y, diff):
    _, index = np.unique(y, axis=0, return_inverse=True)
    delta = np.bincount(index, weights=diff) / np.bincount(index)
    return dict(per_pair=avg(delta), ci95=interval(delta), per_image=avg(diff))


def statistics(reader, y, imgs):
    top, rank, _ = accuracy(reader, imgs, y)
    flags = bridge(imgs)
    record = dict(
        top1=avg(top),
        both=avg(top.all(1)),
        both5=avg((rank <= 5).all(1)),
        upper=avg(top[:, 0]),
        lower=avg(top[:, 1]),
        ink=avg(imgs.mean() / 255),
        bridge=avg(flags[:, 0]),
        sensitivity=[avg(v) for v in flags[:, 1:].T],
        success_bridge=avg(top.all(1) & flags[:, 0]),
    )
    return record, top, flags


def run(a):
    source = a.root / ("pair-" + a.split)
    metrics = json.loads((source / "summary.json").read_text())
    output = a.out or a.root / ("joining-" + a.split)
    output.mkdir(exist_ok=True, parents=True)
    seed = metrics["seed"]
    guide = metrics["guide"]
    steps = metrics["steps"]
    join, config = load_scribe(a.checkpoint or a.root / "joining", a.device)
    single, _ = load_scribe(a.root / "modes", a.device)
    reader, reader_cfg = make_reader(a.root / "kuzu-reader", a.device)
    assert config["classes"] == reader_cfg["classes"]
    bank = JoinBank(a.root / "joining")
    alone = Bank(a.root / "modes")
    summary = dict(seed=seed, guide=guide, steps=steps)
    for split in [a.split + "-novel", a.split]:
        with np.load(source / (split + "-audit.npz")) as check:
            idx = check["indices"]
            y = check["ys"]
            stats = dict(check)
        real = dataset(a.root, True, split, config["classes"])
        assert np.array_equal(real["y"][idx], y) and metrics[split]["key"] == real["key"]
        keep = len(y) if not a.limit else min(a.limit, len(y))
        y = y[:keep]
        ix = idx[:keep]
        stats = {k: v[:keep] for k, v in stats.items()}
        result = dict(
            n=len(y),
            book_count=len(set(real["b"][ix])),
            label_pairs=len(np.unique(y, axis=0)),
            key=real["key"],
        )
        if not a.limit:
            result.update({k: metrics[split][k] for k in ["real", "joint", "apart"]})
        observed = stats["real_bridges"][:, 0]
        probability = np.array([bank.probability(t) for t in y])
        stats["probability"] = probability
        result["expected"] = avg(probability)
        result["brier"] = avg((probability - observed) ** 2)
        result["brier_constant"] = avg((bank.rate - observed) ** 2)
        hints, signal, ids = plans(bank, y, seed)
        stats.update(modes=ids, contact=signal)

        def sample(model, mode, labels, charts, contact=None, dc=0.0, offset=0):
            return make(
                model,
                output,
                split + "-" + mode,
                labels,
                guide,
                seed + offset,
                steps,
                a.batch,
                a.reuse,
                charts=charts,
                consistency=dc,
                contact=contact,
            )

        for method in a.methods:
            if method == "separate":
                q = y.reshape(-1, 1)
                charts = np.stack(
                    [alone.lookup(c[0], seed + 374600 + i)[0] for i, c in enumerate(q)]
                )
                img = sample(single, method, q, charts, offset=374600).reshape(-1, 128, 64)
            elif method == "hint":
                img = expand(hints.reshape(-1, 16, 16)).reshape(-1, 128, 64)
            elif method == "no_signal":
                img = sample(join, method, y, hints, None)
            elif method in ("natural", "projected"):
                img = sample(join, method, y, hints, signal, 0.45 if method == "projected" else 0.0)
            elif method in ("open", "closed"):
                alt, sign, ids = plans(bank, y, seed, method == "closed")
                stats[method + "_modes"] = ids
                img = sample(join, method, y, alt, sign)
            elif method in ("signal_on", "signal_off"):
                img = sample(
                    join, method, y, hints, np.full(len(y), 2 if method == "signal_on" else 1)
                )
            else:
                raise ValueError(method)
            info, top, flags = statistics(reader, y, img)
            stats[method + "_top"] = top
            stats[method + "_bridges"] = flags
            if method in ("natural", "projected", "no_signal"):
                info["difference_joint"] = paired(y, top.all(1) * 1.0 - stats["joint_top"].all(1))
                info["condition_accuracy"] = avg(flags[:, 0] == (signal == 2))
            result[method] = info
            print(split, method, info, flush=True)
        for k, left, right in [
            ("combined_control", "open", "closed"),
            ("fixed_hints", "signal_off", "signal_on"),
        ]:
            if left in result and right in result:
                off = stats[left + "_bridges"][:, 0]
                on = stats[right + "_bridges"][:, 0]
                result[k] = dict(
                    delta=paired(y, on * 1.0 - off),
                    gain=avg(on & ~off),
                    reverse=avg(off & ~on),
                    both_read=avg(stats[left + "_top"].all(1) & stats[right + "_top"].all(1)),
                    changed_and_read=avg(
                        on & ~off & stats[left + "_top"].all(1) & stats[right + "_top"].all(1)
                    ),
                )
        summary[split] = result
        np.savez(output / (split + "-audit.npz"), **stats)
        (output / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")


METHODS = [
    "hint",
    "separate",
    "natural",
    "projected",
    "open",
    "closed",
    "no_signal",
    "signal_off",
    "signal_on",
]
if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--batch", type=int, default=64)
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--split", choices=["val", "test"], default="test")
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--methods", nargs="+", choices=METHODS, default=METHODS)
    p.add_argument("--limit", type=int, default=0)
    a = p.parse_args()
    if a.limit and not a.out:
        p.error("--out required when testing a subset")
    run(a)
