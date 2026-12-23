"""Hold out new weight pairs and render aligned evidence for residual training."""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from comparison import read
from highres import IPAMJ, images, render_split
from metrics import save_json
from outline import compile_otf
from prepare import ROOT, digest, split
from quality import SIZES
from weight import AUDIT, infer, reference

WEIGHTS = (300, 500, 700)
OFFSET = 16384
TRAINING = 8192
CANARY = 1024
MORE_WEIGHTS = (300, 350, 500, 600, 700)


def training_source(part):
    return "train" if part == "extra" else part


def conditions(part):
    if part == "extra":
        return MORE_WEIGHTS
    return WEIGHTS if part == "train" else AUDIT


def new_pairs(root, *, additional=False):
    """Reuse the prior image-only QA population, never its weight labels."""
    old = root / "qa/confirm/manifest.json"
    pool = root / "full/split.json"
    meta = read(old)
    if meta["pool"] != digest(pool):
        raise ValueError("mismatched confirmation sample")
    all_test = {r["id"]: r for r in read(pool)["splits"]["test"]}
    subset = meta["rows"][CANARY:] if additional else meta["rows"][:CANARY]
    records = [all_test[r["id"]] for r in subset]
    expected = 512 if additional else CANARY
    prior = (
        ("train", "validation", "test", "confirm")
        if additional
        else ("train", "validation", "test")
    )
    for k in ("id", "codepoint", "source", "kage"):
        excluded = {r[k] for part in prior for r in read(root / f"{part}.json")}
        if {r[k] for r in records} & excluded or len(
            {r[k] for r in records}
        ) != expected:
            raise ValueError("duplicate old or new weight pairs")
    if any(split(r["radical"]) != "test" for r in records):
        raise ValueError("invalid test radical")
    for row in records:
        row["strokes"] = len(row["kage"].split("$"))
    target = "reserve512" if additional else "confirm"
    source = root / f"{target}.json"
    if source.exists() and read(source) != records:
        raise ValueError("different reserve")
    save_json(source, records)
    render_split(root / target, records, IPAMJ, {}, (128, 256), source)


def anchor(root):
    path = root / "conditional/epoch-012.bpk"
    run = read(path.parent / "training.json")[-1]
    stamps = read(root / "train/weights.json")
    if (
        run["pairs"] + run["offset"] > OFFSET * len(stamps["anchors"])
        or 550 in stamps["anchors"]
        or stamps["source"] != digest(root / "train/manifest.json")
        or Path(run["target"]).resolve() != (root / "train/weights256.raw").resolve()
        or stamps["masks"]["weights256.raw"] != digest(Path(run["target"]))
    ):
        raise ValueError("bad master training block")
    return path


def selected(root, part):
    records = read(root / training_source(part) / "manifest.json")["rows"]
    choice = slice(OFFSET, OFFSET + TRAINING) if part == "train" else slice(None)
    if part == "extra":
        choice = slice(OFFSET + TRAINING, None)
    rows = records[choice]
    if part == "extra" and (
        not rows or any(split(r["radical"]) != "train" for r in rows)
    ):
        raise ValueError("invalid independent training suffix")
    if part == "train" and (
        len(rows) != TRAINING or any(split(r["radical"]) != "train" for r in rows)
    ):
        raise ValueError("refinement samples must be in training")
    return rows, choice


def location(root, part):
    return root / "master" / part


def dataset(root, part, verify=True):
    folder = location(root, part)
    entry = read(folder / "dataset.json")
    if entry["source"] != digest(
        root / training_source(part) / "manifest.json"
    ) or entry["model"] != digest(root / "conditional/epoch-012.bpk"):
        raise ValueError("mismatched source data")
    rows, selection = selected(root, part)
    weights = conditions(part)
    if entry["weights"] != list(weights) or entry["ids"] != [r["id"] for r in rows]:
        raise ValueError("changed weight rows")

    def masks(name, s):
        path = folder / f"{name}-{s}.raw"
        if verify and digest(path) != entry["files"][path.name]:
            raise ValueError("changed cached weight image")
        return np.memmap(path, np.uint8, "r", shape=(len(rows), len(weights), s, s))

    return (
        rows,
        images(root / training_source(part), "src", 256, check=verify)[selection],
        masks("base", 256),
        {s: masks("target", s) for s in SIZES},
    )


def create(root, part):
    out = location(root, part)
    if (out / "dataset.json").exists():
        raise FileExistsError(out)
    out.mkdir(exist_ok=True, parents=True)
    start = time.monotonic()
    weights = conditions(part)
    model = anchor(root)
    rows, sl = selected(root, part)
    data = images(root / training_source(part), "src", 256)[sl]
    n = len(data)

    def file(name, s):
        return np.memmap(
            out / f"{name}-{s}.raw", np.uint8, "w+", shape=(n, len(weights), s, s)
        )

    coarse = file("base", 256)
    targets = {s: file("target", s) for s in SIZES}
    overflow = {}
    if part in ("train", "extra"):
        spec = root / "train.json"
        if digest(spec) != read(root / "train/manifest.json")["sources"][str(spec)]:
            raise ValueError("changed trainer source")
        glyphs = [r["kage"] for r in read(spec)[sl]]

        def block(pair):
            i, w = pair
            truth, _, outside = compile_otf(
                {"glyphs": glyphs[i : i + 96], "dependencies": {}, "weight": w}, SIZES
            )
            for s, layers in truth.items():
                targets[s][i : i + len(layers), weights.index(w)] = layers
            return {
                f"{w}-{s}": [i + j - 1 for j in group] for s, group in outside.items()
            }

        with ThreadPoolExecutor(max_workers=3) as workers:
            pairs = [(j, w) for j in range(0, n, 96) for w in weights]
            for i, info in enumerate(workers.map(block, pairs)):
                for k, lst in info.items():
                    overflow.setdefault(k, []).extend(lst)
                if i % 48 == 0:
                    print(
                        part,
                        "compiled",
                        i,
                        len(pairs),
                        round(time.monotonic() - start, 1),
                        flush=True,
                    )
    else:
        for j, w in enumerate(weights):
            truth, over = reference(root, part, w)
            for s, value in truth.items():
                targets[s][:, j] = value
            overflow.update(
                {f"{w}-{s}": [g - 1 for g in gids] for s, gids in over.items()}
            )
    for j, w in enumerate(weights):
        for k in range(0, n, 2048):
            coarse[k : k + 2048, j] = infer(model, data[k : k + 2048], w)
            print(part, w, k, round(time.monotonic() - start, 2), flush=True)
    files = {}
    for arr in (coarse, *targets.values()):
        arr.flush()
        files[Path(arr.filename).name] = digest(Path(arr.filename))
    save_json(
        out / "dataset.json",
        {
            "source": digest(root / training_source(part) / "manifest.json"),
            "model": digest(model),
            "ids": [r["id"] for r in rows],
            "weights": list(weights),
            "files": files,
            "overflow": overflow,
            "renderer": digest(ROOT / "target/release/examples/glyph_lab_otf"),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "parts",
        nargs="+",
        choices=[
            "train",
            "validation",
            "confirm",
            "gj",
            "reserve",
            "extra",
            "reserve512",
        ],
    )
    args = parser.parse_args()
    for part in args.parts:
        if part == "reserve":
            new_pairs(args.root)
        else:
            if part == "reserve512":
                new_pairs(args.root, additional=True)
            create(args.root, part)
