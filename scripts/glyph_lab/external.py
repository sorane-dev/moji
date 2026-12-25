"""Paired IPAmj input ablation, validation only. Keep the decoding parameters fixed."""

import argparse
from pathlib import Path

from experiment import decode, predict
from metrics import evaluate, load, save_json, summary
from outline import roundtrip


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    data = root / "mj/validation"
    y = load(data, "dst")
    load(data, "ref")
    results = {}
    for name, epoch in [("mj-ink", 10), ("mj-external", 8)]:
        masks = predict(
            data / "ref.raw", root / name, epoch, root / name / "ref-validation.raw"
        )
        pred = decode(masks, 1.0, 6.0)
        images, nbytes, overflow = roundtrip(pred, fractional=True)
        results[name] = {
            "metrics": summary(evaluate(y, images[128])),
            "bytes": nbytes,
            "overflow": overflow,
        }
        print(name, results[name])
    save_json(root / "external.json", results)


if __name__ == "__main__":
    main()
