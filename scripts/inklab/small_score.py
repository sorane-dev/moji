"""Audit optical size effects with a second, small-size-aware reader."""

import argparse
import json
from pathlib import Path

import numpy as np
from archive import ROOT
from recognize import make_reader
from small_reader import reduce
from sorts import Fount
from sorts_data import data
from sorts_score import classify, per_type
from sources import hash_of


def run(root, folder):
    net, config = make_reader(root / "small-reader", "cpu")
    book = Fount(root / "sorts")
    assert config["classes"] == book.classes
    out = root / folder
    split = json.loads((out / "summary.json").read_text())["split"]
    metrics = {}
    keys = []
    for n in (2, 3):
        with np.load(out / f"{n}-audit.npz") as z:
            targets = ["large"] + [
                f"{size}_0_{mode}"
                for size in (24, 16)
                for mode in ("base", "uniform", "fine", "balanced")
            ]
            y = z["y"]
            keys.extend(z["text"])
            captures, labels, ids, height = data(root, n, split, True)
            with np.load(root / f"sorts-{split}/{n}-audit.npz") as a:
                wanted = a["idx"]
            loc = np.searchsorted(ids, wanted)
            assert np.array_equal(ids[loc], wanted) and np.array_equal(y, labels[loc])
            preds = {}
            for name in [*targets, "real16", "real24"]:
                if name.startswith("real"):
                    size = int(name[4:])
                    field = np.stack(
                        [reduce(captures[i], n, round(height[i] / 100), size) for i in loc]
                    )
                else:
                    field = z[name]
                pred, _ = classify(net, book, field)
                preds[name] = pred
                metrics.setdefault(name, []).extend((pred == y).all(1))
            np.savez_compressed(out / f"{n}-small.npz", **preds)
    report = dict(
        checkpoint=json.loads((root / "small-reader/best.json").read_text()),
        model=hash_of(root / "small-reader/model.safetensors"),
    )
    all_stats = {key: per_type(keys, v) for key, v in metrics.items()}
    report["full"] = all_stats
    for k, v in all_stats.items():
        print(folder, k, v["mean"], v["ci"])
    report["delta"] = {}
    for size in [16, 24]:
        fine = np.asarray(metrics[f"{size}_0_fine"], float)
        for mode in ["base", "uniform"]:
            k = f"{size}_0_{mode}"
            report["delta"][k] = per_type(keys, fine - metrics[k])
            report["delta"]["balanced_" + k] = per_type(
                keys, np.asarray(metrics[f"{size}_0_balanced"], float) - metrics[k]
            )
    (out / "size-reader.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--folder", default="optical-test")
    run(**vars(p.parse_args()))
