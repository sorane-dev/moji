"""Measure out-of-domain transfer against existing Bunsen Gothic, not GJ ground truth."""

import argparse
import json
from pathlib import Path

import numpy as np
from experiment import apply
from metrics import evaluate, load, save_json, summary
from outline import roundtrip
from PIL import Image
from prepare import digest


def main():
    p = argparse.ArgumentParser()
    p.add_argument("lab", type=Path)
    root = p.parse_args().lab
    plan = json.loads((root / "mj-eval/selection.json").read_text())
    opt = next(
        r["options"]
        for r in plan["finalists"]
        if r["options"]["kind"] == plan["winner"]
    )
    for data in [root / "mj/test", root / "gj"]:
        rows = json.loads((data / "manifest.json").read_text())["rows"]
        y = load(data, "dst")
        result = {
            "model": opt,
            "manifest": digest(data / "manifest.json"),
            "rows": rows,
            "metrics": {},
        }
        tiles = []
        for view in ["src", "ref"]:
            if data.name == "test" and view == "src":
                continue
            x = load(data, view)
            pred = apply(opt, data, data, view)
            output, size, overflow = roundtrip(pred, fractional=True)
            tiles.extend([x, output[128]])
            scores = evaluate(y, output[128])
            for row, m in zip(rows, scores, strict=True):
                row[view] = m
            metrics = {
                "all": summary(scores),
                "overflow": len(overflow[128]),
                "bytes": size,
            }
            if data.name == "gj":
                for flag in [True, False]:
                    metrics["cursive" if flag else "regular"] = summary(
                        [m for r, m in zip(rows, scores) if r["cursive"] == flag]
                    )
            result["metrics"][view] = metrics
            print(data.name, view, metrics, flush=True)
        tiles.append(y)
        examples = np.linspace(0, len(rows) - 1, 8, dtype=int).tolist()
        grid = np.vstack([np.hstack([a[i] for a in tiles]) for i in examples])
        Image.fromarray(255 - grid).save(data / "transfer.png")
        result["examples"] = [rows[i]["id"] for i in examples]
        save_json(data / "transfer.json", result)


if __name__ == "__main__":
    main()
