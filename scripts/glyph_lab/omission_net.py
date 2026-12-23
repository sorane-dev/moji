"""Adapt a learned MJ inspection model to GJ omissions by grouped cross-fitting."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from fault_audit import coordinates
from fault_net import (
    Locator,
    labels,
    load,
    objective,
    path_for,
    peak,
    predict,
    threshold,
)
from metrics import save_json
from omission_data import FOLDS, indices, open_data
from phase import record
from prepare import digest
from torch.nn import functional as F

BUDGETS = (0.01, 0.05, 0.10)
KINDS = ("paired", "blind")
RATE = 0.01


def operating_points(negative, positive, answers):
    """Only use the calibration subset, never the fold to be reviewed."""
    if not (len(positive) == len(answers) and len(negative) and len(answers)):
        raise ValueError("missing calibration pairs")
    a, b = peak(negative), peak(positive)
    correct = answers[(np.arange(len(positive)), *coordinates(positive))] > 0
    stats = {
        "n": len(a),
        "perturbed": len(b),
        "located": int(correct.sum()),
        "rates": {},
    }
    # Discrete area of the joint detection + localization curve up to 10%.
    grade = 0.0
    for k in range(1, 11):
        cut = threshold(a, k / 100)
        flagged = b > cut
        count = int((correct & flagged).sum())
        grade += count / len(b) / 10
        if k / 100 in BUDGETS:
            stats["rates"][str(k / 100)] = {
                "threshold": cut,
                "baseline": int((a > cut).sum()),
                "changed": int(flagged.sum()),
                "correct": count,
            }
    stats["grade"] = grade
    return stats


def evidence(data, modified, i):
    return (
        (data["edited"][i], data["ref"][i], data["warped"][i]),
        (modified["changed"][0, i], data["ref"][i], modified["aligned"][0, i]),
    )


def draw(data, changed, batch):
    v, i = batch.T
    first = (changed["changed"][v, i], data["ref"][i], changed["aligned"][v, i])
    n = len(i) // 2
    dataset = (data["edited"][i[:n]], data["ref"][i[:n]], data["warped"][i[:n]])
    targets = labels(data["edited"][i], first[0])
    y = np.concatenate([targets, np.zeros_like(targets[:n])])
    x = np.stack(
        [np.concatenate([u, v]) for u, v in zip(first, dataset, strict=True)], axis=1
    )
    return torch.from_numpy(x).float() / 255, torch.from_numpy(y).float()


def location_loss(outputs, y, positives):
    """Also ask the best real change to outrank unchanged parts of a glyph."""
    logits = outputs[:positives].flatten(1)
    ink = y[:positives].flatten(1) > 0
    best = logits.masked_fill(~ink, -1e3).amax(1)
    false = logits.masked_fill(ink, -1e3).amax(1)
    # The last half of the inputs are paired unchanged candidates.
    untouched = outputs[positives:].flatten(1).amax(1)
    return (
        objective(outputs, y)
        + 0.08 * F.softplus(false - best + 1).mean()
        + 0.04 * F.softplus(untouched - best[: len(untouched)] + 2).mean()
    )


def file(root, kind, fold):
    return root / f"omission/{kind}-{fold}.npz"


def trained(root, kind, fold):
    path = file(root, kind, fold)
    meta = read(path.with_suffix(".json"))
    if (
        meta["model"] != digest(path)
        or meta["input"] != digest(root / "omission/data.json")
        or meta["initial"] != digest(path_for(root, kind))
        or meta["fold"] != fold
        or meta["kind"] != kind
    ):
        raise ValueError("unrecognized fold inputs")
    net = Locator(kind)
    with np.load(path, allow_pickle=False) as params:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in params.items()})
    return net.to(memory_format=torch.channels_last).eval(), meta


def train(root, kind, fold, epochs, threads):
    start = monotonic()
    path = file(root, kind, fold)
    if path.exists():
        raise FileExistsError(path)
    torch.set_num_threads(threads)
    torch.manual_seed(184066 + fold)
    rng = np.random.default_rng(26067 + fold)
    _, data, changed, doc = open_data(root)
    train, validation, test = indices(doc, fold)
    # Only one omission per validation glyph. No scores are computed on the
    # outer fold until the training and calibration of *every* fold finish.
    intact, altered = evidence(data, changed, validation)
    ready = np.asarray(doc["eligible"][0])[validation]
    altered = tuple(x[ready] for x in altered)
    target = labels(intact[0][ready], altered[0])
    model = load(root, kind)
    opt = torch.optim.AdamW(model.parameters(), lr=0.00125)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00008)
    best = -np.inf
    history = []
    for epoch in range(epochs + 1):
        if epoch:
            model.train()
            for batch in np.array_split(rng.permutation(train), len(train) // 24):
                x, y = draw(data, changed, batch)
                loss = location_loss(model(x), y, len(batch))
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(
                    model.parameters(), 1.0, error_if_nonfinite=True
                )
                opt.step()
            sched.step()
        model.eval()
        score = operating_points(
            predict(model, intact), predict(model, altered), target
        )
        history.append(
            {"epoch": epoch, "seconds": round(monotonic() - start, 2), **score}
        )
        print(
            kind,
            fold,
            epoch,
            history[-1]["seconds"],
            round(score["grade"], 4),
            score["located"],
            score["rates"][str(RATE)],
            flush=True,
        )
        if score["grade"] > best:
            best = score["grade"]
            chosen = epoch
            record(path, model)
    save_json(
        path.with_suffix(".json"),
        {
            "kind": kind,
            "fold": fold,
            "input": digest(root / "omission/data.json"),
            "initial": digest(path_for(root, kind)),
            "model": digest(path),
            "chosen": chosen,
            "training_cases": len(train),
            "validation_n": len(validation),
            "held_back": len(test),
            "history": history,
            "threads": threads,
            "torch": str(torch.__version__),
        },
    )
    restored, _ = trained(root, kind, fold)
    replay = operating_points(
        predict(restored, intact), predict(restored, altered), target
    )
    if replay["grade"] != best:
        raise ValueError("calibration did not replay")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("kind", choices=KINDS)
    parser.add_argument("--epochs", type=int, default=9)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument(
        "--folds", type=int, nargs="+", choices=range(FOLDS), default=range(FOLDS)
    )
    a = parser.parse_args()
    for fold in a.folds:
        train(a.root, a.kind, fold, a.epochs, a.threads)
