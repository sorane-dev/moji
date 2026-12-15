"""Verify likely missing strokes by comparing renderings of the same label.

Only real training letters paired across two cuts and stochastic damage enter
training. Synthetic development cases are drawn inside this same partition.
Use witness_policy.py for the separate test of usefulness on generated fonts.
"""

from argparse import ArgumentParser
from pathlib import Path
import copy
import json
import math
from time import monotonic

import numpy as np
import torch
from scipy.stats import rankdata

from blocks import save_weights, ema_update, seed_all
from cool import pace
from sources import ROOT, hash_of
from witness_net import Witness, cost
from witness_data import load
from witness_cases import Examples


def average_precision_score(target, score):
    # Step area under precision–recall; ties enter at the same threshold.
    order = np.argsort(-score)
    end = np.flatnonzero(np.r_[np.diff(score[order]) != 0, True])
    hits = target[order].cumsum()[end]
    return (np.diff(np.r_[0, hits]) * (hits / (end + 1))).sum() / max(1, hits[-1])


def roc_auc_score(target, score):
    n = target.sum()
    return (rankdata(score)[target].sum() - n * (n + 1) / 2) / (n * (len(target) - n))


@torch.inference_mode()
def develop(net, data, seed):
    rng = np.random.default_rng(seed)
    batch = 64
    rec = []
    for j in range(0, len(data.tiles) - batch + 1, batch):
        tiles, labels = data.batch(rng, batch, np.arange(j, j + batch))
        logits, match = net(tiles)
        pace(data.dev)
        rec.append([x.cpu().numpy() for x in [logits.sigmoid(), labels, match.argmax(1)]])
    prob, truth, found = [np.concatenate(z) for z in zip(*rec, strict=True)]
    # Cells covering at least 1 of 16 pixels. Macro accuracy is per image,
    # with a positive requiring a visible change to 8 black pixels or more.
    hit = truth >= 1 / 16
    actual = truth.sum((1, 2, 3)) >= 8 / 16
    severity = prob.reshape(len(prob), -1)
    score = np.partition(severity, -4, axis=-1)[:, -4:].mean(1)

    def measure(v, t):
        return float(average_precision_score(t.ravel(), v.ravel()))

    record = dict(
        queries=len(truth),
        bad=int(actual.sum()),
        positive_fraction=float(hit.mean()),
        correct_match=float(np.mean(found == np.arange(len(found)) % batch)),
        ap_cells=measure(prob, hit),
        ap_ink=measure(prob[..., 0], hit[..., 0]),
        ap_extra=measure(prob[..., 1], hit[..., 1]),
        ap_letters=measure(score, actual),
        roc=float(roc_auc_score(actual, score)),
    )
    record["score"] = (
        record["ap_cells"] + 0.3 * record["ap_letters"] + 0.1 * record["correct_match"]
    )
    return record


def train(a):
    folder = a.out or a.root / "witness"
    folder.mkdir(exist_ok=True, parents=True)
    state = folder / "state.pt"
    if state.is_file() and not a.resume:
        raise ValueError("supply --resume or a new destination")
    start = monotonic()
    src = a.data or a.root / "witness-data"
    info, x, n = load(src)
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    order = rng.permutation(len(x))
    hold = order[:640]
    train = order[640:]
    dev = Examples(x[hold], n[hold], a.device)
    cases = Examples(x[train], n[train], a.device)
    del x, n
    setup = dict(width=a.width, depth=a.depth, dimension=a.dimension)
    model = Witness(**setup).to(a.device)
    net = copy.deepcopy(model).eval().requires_grad_(False)
    settings = dict(
        model=setup,
        parameters=sum(q.numel() for q in model.parameters()),
        source=hash_of(src / "config.json"),
        training=len(train),
        validation="".join(info["chars"][i] for i in hold),
        augmentation=2,
        contrast=a.contrast,
        seed=a.seed,
        steps=a.steps,
        check=a.check,
        lr=a.lr,
        batch=a.batch,
    )
    print("training", settings["training"], settings["parameters"], flush=True)
    assert len(set(settings["validation"])) == len(hold)
    optim = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.015)
    first, best = 0, -1
    if state.exists():
        mem = torch.load(state, map_location=a.device, weights_only=True)
        if mem["settings"] != settings:
            raise ValueError("incompatible state")
        model.load_state_dict(mem["weights"])
        net.load_state_dict(mem["ema"])
        optim.load_state_dict(mem["optim"])
        rng.bit_generator.state = mem["rng"]
        best, first = mem["best"], mem["step"]
        del mem
    else:
        (folder / "config.json").write_text(
            json.dumps(settings, indent=1, ensure_ascii=False) + "\n"
        )
    acc = 0.0
    seen = 0
    for j in range(first + 1, a.steps + 1):
        lr = (
            a.lr
            * min(1.0, 0.1 + j / 350)
            * (0.08 + 0.92 * math.cos(0.5 * math.pi * j / a.steps) ** 2)
        )
        for g in optim.param_groups:
            g["lr"] = lr
        tiles, target = cases.batch(rng, a.batch)
        optim.zero_grad(set_to_none=True)
        val, stats = cost(model(tiles), target, contrast=a.contrast)
        val.backward()
        grad = torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
        optim.step()
        ema_update(net, model, min(0.993, j / (j + 9)))
        acc = acc + stats
        seen += 1
        pace(a.device)
        if j in (1, 6, 20, 100) or j % 250 == 0 or j == a.steps:
            r = acc.cpu().numpy() / seen
            if not np.isfinite(r).all() or not math.isfinite(float(grad)):
                raise ArithmeticError("nonfinite comparison step")
            print(j, r.round(4), round(float(grad), 3), round(monotonic() - start, 2), flush=True)
            acc, seen = 0.0, 0
        if j % a.check == 0 or j == a.steps:
            report = develop(net, dev, a.seed + 8)
            report["step"] = j
            score = report["score"]
            if score > best:
                best = score
                save_weights(net, folder)
                (folder / "best.json").write_text(json.dumps(report, indent=1) + "\n")
            with (folder / "history.jsonl").open("a") as log:
                print(json.dumps(report), file=log)
            print(
                "val",
                j,
                {
                    k: round(v, 4)
                    for k, v in report.items()
                    if k.startswith("ap_") or k in ("score", "correct_match", "roc")
                },
                flush=True,
            )
            torch.save(
                dict(
                    settings=settings,
                    weights=model.state_dict(),
                    optim=optim.state_dict(),
                    ema=net.state_dict(),
                    step=j,
                    best=best,
                    rng=rng.bit_generator.state,
                ),
                state.with_suffix(".tmp"),
            )
            state.with_suffix(".tmp").replace(state)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--data", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--seed", type=int, default=42551)
    p.add_argument("--width", type=int, default=64)
    p.add_argument("--depth", type=int, default=96)
    p.add_argument("--dimension", type=int, default=192)
    p.add_argument("--lr", type=float, default=0.00065)
    p.add_argument("--steps", type=int, default=14400)
    p.add_argument("--check", type=int, default=800)
    p.add_argument("--batch", type=int, default=64)
    p.add_argument("--contrast", type=float, default=0.18)
    p.add_argument("--resume", action="store_true")
    train(p.parse_args())
