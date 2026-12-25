"""Train guide-only, context-only and paired discriminators with Burn/wgpu."""

import argparse
import os
import subprocess
from pathlib import Path

import numpy as np
from comparison import read
from metrics import save_json
from prepare import ROOT, digest
from terminal_data import DATA, dataset
from terminal_eval import EVAL, HOLD, OPS, VALID, by_type, grade, method, verify

EXE = ROOT / "target/release/examples/glyph_choice"
SEED = 538113
ROUNDS = 13
VIEWS = ("paired", "context", "guide", "second")
EPOCHS = (1, 2, 4, 6, 8, 10, 12, ROUNDS)


def configuration(root, view):
    paired = view == "second"
    return {
        "split": verify(root),
        "binary": digest(EXE),
        "seed": SEED + int(paired),
        "view": "paired" if paired else view,
        "epochs": ROUNDS,
        "batch": 128,
        "device": "wgpu",
    }


def directory(root, view):
    return root / "terminals" / view


def options(doc):
    return [
        "--device",
        doc["device"],
        "--view",
        doc["view"],
        "--batch",
        str(doc["batch"]),
    ]


def confirm(root, view):
    folder = directory(root, view)
    settings = configuration(root, view)
    data = read(folder / "training.json")
    proof = read(folder / "fit.json")
    if (
        len(data) != ROUNDS
        or proof["config"] != settings
        or proof["history"] != digest(folder / "training.json")
        or proof["weights"] != [digest(folder / f"epoch-{j:03}.bpk") for j in EPOCHS]
    ):
        raise ValueError("training history mismatch")
    for i, row in enumerate(data, 1):
        if (
            row["epoch"] != i
            or row["n"] != read(root / "terminals/split.json")["n"]
            or Path(row["input"]).resolve()
            != (root / f"terminals/train/{DATA}").resolve()
            or Path(row["labels"]).resolve()
            != (root / "terminals/train/indices.tsv").resolve()
            or any(row[k] != settings[k] for k in ("batch", "seed", "device", "view"))
            or row["initial"] is not None
        ):
            raise ValueError("unexpected checkpoint source")
    return settings


def train(root, view):
    folder = directory(root, view)
    if folder.exists():
        raise FileExistsError(folder)
    dataset(root, "train")
    spec = configuration(root, view)
    subprocess.run(
        [
            EXE,
            "--input",
            root / "terminals/train" / DATA,
            "--labels",
            root / "terminals/train/indices.tsv",
            "--out",
            folder,
            "--epochs",
            str(ROUNDS),
            "--seed",
            str(spec["seed"]),
            *options(spec),
        ],
        check=True,
    )
    save_json(
        folder / "fit.json",
        {
            "config": spec,
            "history": digest(folder / "training.json"),
            "weights": [digest(folder / f"epoch-{j:03}.bpk") for j in EPOCHS],
        },
    )
    confirm(root, view)


def forecast(root, view, part, meta, epoch, spec):
    folder = directory(root, view)
    dest = folder / f"{part}-{epoch:03}.f32"
    subprocess.run(
        [
            EXE,
            "--input",
            root / "terminals" / part / DATA,
            "--initial",
            folder / f"epoch-{epoch:03}.bpk",
            "--out",
            dest,
            *options(spec),
        ],
        check=True,
    )
    values = np.fromfile(dest, "<f4").reshape(-1, OPS)
    if values.shape != (len(meta), OPS) or not np.isfinite(values).all():
        raise ValueError("invalid prediction array")
    out = np.zeros(len(meta), float)
    ids = np.flatnonzero(meta[:, 2] < OPS)
    out[ids] = values[ids, meta[ids, 2].astype(int)]
    return out


def assess(root, view):
    spec = confirm(root, view)
    folder = directory(root, view)
    _, info, mask, _ = dataset(root, VALID)
    scores = []
    decisions = {}
    for epoch in EPOCHS:
        raw = forecast(root, view, VALID, info, epoch, spec)
        decisions[epoch] = raw
        entry, _ = by_type(raw, info, mask)
        scores.append(
            {
                "epoch": epoch,
                "grade": grade(entry),
                "quality": entry,
                "checkpoint": digest(folder / f"epoch-{epoch:03}.bpk"),
            }
        )
        print(view, epoch, scores[-1]["grade"], flush=True)
    chosen = max(scores, key=lambda x: x["grade"])["epoch"]
    lock = folder / "selection.json"
    plan = {"fit": digest(folder / "fit.json"), "history": scores, "chosen": chosen}
    if lock.exists() and read(lock) != plan:
        raise ValueError("validation changed")
    save_json(lock, plan)
    estimates = {VALID: decisions[chosen]}
    for part in HOLD:
        _, info, _, _ = dataset(root, part)
        estimates[part] = forecast(root, view, part, info, chosen, spec)
    method(root, view, estimates, {"source": digest(lock), "epoch": chosen})


def cached(root, key):
    folder = directory(root, key)
    data = read(folder / "audit.json")
    p = folder / "evidence.npz"
    if (
        data["source"] != verify(root)
        or data["scores"] != digest(p)
        or data["trial"] != key
    ):
        raise ValueError("previous audit changed")
    with np.load(p, allow_pickle=False) as values:
        return {k: values[k] for k in EVAL}


def merge(root):
    inputs = ("paired", "second", "trees", "guide", "context")
    previous = {k: cached(root, k) for k in inputs}
    choices = {
        "twins": (0.5, 0.5, 0, 0, 0),
        "combined": (0.30, 0.30, 0.4, 0, 0),
        "panel": (0.3, 0.3, 0.2, 0.1, 0.1),
        "paired": (1, 0, 0, 0, 0),
        "trees": (0, 0, 1, 0, 0),
        "context": (0, 0, 0, 0, 1),
        "guide": (0, 0, 0, 1, 0),
    }
    ref = {k: digest(directory(root, k) / "audit.json") for k in inputs}

    def blend(part, choice):
        return sum(
            w * previous[k][part] for w, k in zip(choices[choice], inputs, strict=True)
        )

    _, info, valid, _ = dataset(root, VALID)
    gradebook = {k: grade(by_type(blend(VALID, k), info, valid)[0]) for k in choices}
    best = max(gradebook, key=gradebook.get)
    record = {
        "sources": ref,
        "inputs": list(inputs),
        "selection": best,
        "weights": {k: list(x) for k, x in choices.items()},
        "grades": gradebook,
    }
    dest = root / "terminals/selection.json"
    if dest.exists() and read(dest) != record:
        raise ValueError("changed decision")
    save_json(dest, record)
    method(root, "selected", {part: blend(part, best) for part in EVAL}, record)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=("train", "assess", "both", "merge"))
    p.add_argument("--views", nargs="+", choices=VIEWS, default=VIEWS)
    a = p.parse_args()
    os.environ.setdefault("VK_DRIVER_FILES", "/usr/share/vulkan/icd.d/radeon_icd.json")
    if a.stage == "merge":
        merge(a.root)
    else:
        for view in a.views:
            if a.stage in ("train", "both"):
                train(a.root, view)
            if a.stage in ("assess", "both"):
                assess(a.root, view)
