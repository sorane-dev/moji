"""Train and calibrate the whole-strip detector on MJ training radicals only.

In either direction the readout sees the *other*, unchanged endpoint. The
current endpoint being inspected is used to calculate a deviation only after
the predicted spatial likelihood has been saved.
"""

import argparse
import subprocess
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from extent_data import GROUP, PIXEL, SIDE, load
from join_data import SETS
from metrics import save_json
from prepare import ROOT, digest
from scipy.special import log_softmax

TOOL = ROOT / "target/release/examples/glyph_extent"
SEED = 826043
MODES = ("paired", "guide", "context")
EPOCHS = (2, 4, 6, 8, 10, 12)
BATCH = 224
RATE = 0.0012


def table(info, valid):
    if (
        info.shape != (len(valid), 6)
        or valid.dtype != bool
        or not valid.any()
        or not np.isin(info[:, 2], [0, 1]).all()
        or not np.isfinite(info).all()
    ):
        raise ValueError("invalid queries")
    # Column zero predicts the left / upper end from the opposite end.
    index = np.repeat(np.flatnonzero(valid), 2)
    direction = np.tile([1, 0], len(index) // 2)
    known = info[index, 4 + direction]
    unknown = info[index, 5 - direction]
    return np.column_stack((index, info[index, 2], direction, known)), unknown


def prepare(root, part):
    _, info, valid, _ = load(root, part)
    folder = root / GROUP / part
    rows, truth = table(info, valid if part == "train" else np.ones(len(info), bool))
    target = folder / "queries.tsv"
    np.savetxt(target, rows, fmt=("%d", "%d", "%d", "%.7g"), delimiter="\t")
    output = None
    if part == "train":
        output = folder / "endpoints.tsv"
        np.savetxt(output, truth, fmt="%.7g")
    return target, output, len(rows)


def config(root, key):
    return {
        "mode": key,
        "device": "wgpu",
        "tool": digest(TOOL),
        "checkpoints": list(EPOCHS),
        "seed": SEED + MODES.index(key),
        "batch": BATCH,
        "lr": RATE,
        "data": digest(root / GROUP / "train/index.json"),
        "queries": digest(root / GROUP / "train/queries.tsv"),
        "labels": digest(root / GROUP / "train/endpoints.tsv"),
    }


def train(root, key):
    queries, labels, n = prepare(root, "train")
    folder = root / GROUP / key
    folder.mkdir(parents=True, exist_ok=True)
    conf = config(root, key)
    cmd = [
        str(TOOL),
        "--device",
        "wgpu",
        "--input",
        str(queries.parent / "strips.raw"),
        "--queries",
        str(queries),
        "--labels",
        str(labels),
        "--epochs",
        str(EPOCHS[-1]),
        "--view",
        key,
        "--batch",
        str(BATCH),
        "--seed",
        str(conf["seed"]),
        "--lr",
        str(RATE),
        "--out",
        str(folder),
    ]
    subprocess.run(cmd, check=True)
    rows = read(folder / "training.json")
    if len(rows) != EPOCHS[-1] or any(
        r["epoch"] != j + 1
        or r["n"] != n
        or r["seed"] != conf["seed"]
        or r["batch"] != BATCH
        or r["device"] != "wgpu"
        or r["view"] != key
        or not np.isfinite(r["loss"])
        for j, r in enumerate(rows)
    ):
        raise ValueError("wrong endpoint estimator history")
    save_json(
        folder / "weights.json",
        {
            "config": conf,
            "history": digest(folder / "training.json"),
            "count": n,
            "seconds": sum(x["seconds"] for x in rows),
            "models": {str(k): digest(folder / f"epoch-{k:03}.bpk") for k in EPOCHS},
        },
    )


def checkpoint(root, key, epoch):
    folder = root / GROUP / key
    meta = read(folder / "weights.json")
    file = folder / f"epoch-{epoch:03}.bpk"
    if (
        meta["config"] != config(root, key)
        or meta["history"] != digest(folder / "training.json")
        or meta["models"][str(epoch)] != digest(file)
    ):
        raise ValueError("inconsistent model or training data")
    return file


def infer(root, key, part, epoch):
    if part == "train":
        raise ValueError("separate inference population required")
    queries, _, n = prepare(root, part)
    folder = queries.parent
    weights = checkpoint(root, key, epoch)
    output = folder / f"{key}-{epoch}.raw"
    meta = output.with_suffix(".json")
    expected = {
        "key": key,
        "part": part,
        "weights": digest(weights),
        "binary": digest(TOOL),
        "set": digest(folder / "index.json"),
        "predictors": digest(queries),
        "batch": BATCH,
    }
    if not meta.is_file():
        subprocess.run(
            [
                str(TOOL),
                "--device",
                "wgpu",
                "--input",
                str(folder / "strips.raw"),
                "--queries",
                str(queries),
                "--initial",
                str(weights),
                "--view",
                key,
                "--batch",
                str(BATCH),
                "--out",
                str(output),
            ],
            check=True,
        )
        save_json(meta, {"config": expected, "data": digest(output)})
    if read(meta) != {"config": expected, "data": digest(output)}:
        raise ValueError("wrong band predictions")
    logits = np.fromfile(output, "<f4").reshape(n // 2, 2, SIDE)
    if not np.isfinite(logits).all():
        raise ValueError("invalid endpoint probabilities")
    return logits


def location(logits):
    """Sub-bin posterior mean near the best mode, preserving ambiguity."""
    z = log_softmax(logits, -1)
    grid = (np.arange(SIDE) + 0.5) * PIXEL
    best = z.argmax(-1)
    local = np.abs(np.arange(SIDE) - best[..., None]) <= 6
    w = np.exp(z) * local
    mass = w.sum(-1)
    point = (w @ grid) / np.maximum(mass, 1e-9)
    return point, mass


def measure(logits, info, keep):
    y = info[keep, 4:6]
    estimate, mass = location(logits[keep])
    err = np.abs(estimate - y)
    prob = log_softmax(logits[keep], -1)
    kernel = log_softmax(
        -0.5 * ((y[:, :, None] / PIXEL - np.arange(SIDE) - 0.5) / 1.35) ** 2, -1
    )
    return {
        "n": int(err.size),
        "median": float(np.median(err)),
        "within2": float((err <= 2).mean()),
        "within5": float((err <= 5).mean()),
        "far": int((err > 10).sum()),
        "ce": float(-(np.exp(kernel) * prob).sum(-1).mean()),
        "confident": int((mass > 0.8).sum()),
    }


def choose(root, key):
    _, info, ok, _ = load(root, "validation")
    table = []
    for epoch in EPOCHS:
        scores = infer(root, key, "validation", epoch)
        row = {"epoch": epoch, **measure(scores, info, ok)}
        table.append(row)
        print(key, "validation", row, flush=True)
    best = min(table, key=lambda r: r["ce"])
    save_json(
        root / GROUP / key / "selection.json",
        {
            "source": digest(root / GROUP / key / "weights.json"),
            "validation": digest(root / GROUP / "validation/index.json"),
            "chosen": best,
            "table": table,
        },
    )


def selected(root, key):
    folder = root / GROUP / key
    data = read(folder / "selection.json")
    if (
        data["source"] != digest(folder / "weights.json")
        or data["validation"] != digest(root / GROUP / "validation/index.json")
        or min(data["table"], key=lambda v: v["ce"]) != data["chosen"]
    ):
        raise ValueError("wrong epoch selection")
    return data["chosen"]["epoch"]


def apply(root, key, parts):
    started = monotonic()
    epoch = selected(root, key)
    for part in parts:
        _, info, ok, _ = load(root, part)
        pred = infer(root, key, part, epoch)
        result = {
            "data": digest(root / GROUP / part / f"{key}-{epoch}.json"),
            "selection": digest(root / GROUP / key / "selection.json"),
            "valid": int(ok.sum()),
        }
        if part != "gj":
            result["metrics"] = measure(pred, info, ok)
        print(
            key,
            part,
            result.get("metrics", "no labels"),
            round(monotonic() - started, 1),
            flush=True,
        )
        save_json(root / GROUP / part / f"{key}-metrics.json", result)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("mode", choices=MODES)
    p.add_argument("action", choices=("train", "choose", "infer", "all"))
    p.add_argument(
        "--parts",
        nargs="+",
        choices=SETS[1:],
        default=("test", "confirm", "reserve512", "peer", "gj"),
    )
    a = p.parse_args()
    if a.action in ("train", "all"):
        train(a.root, a.mode)
    if a.action in ("choose", "all"):
        choose(a.root, a.mode)
    if a.action in ("infer", "all"):
        apply(a.root, a.mode, a.parts)
