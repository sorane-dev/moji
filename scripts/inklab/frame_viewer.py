"""Build a standalone specimen of enclosure decisions and their failures."""

import argparse
from pathlib import Path
import json

import numpy as np
from frames import Frames, MODES, STYLES
from sources import ROOT
from viewer import read, write_page, gray64, pack_json


def run(root):
    frames = {}
    examples = {}
    for name in STYLES:
        frames[name] = []
        for split in ("gallery", "test"):
            folder = root / ("frame-" + split)
            data = json.loads(read(folder / (name + ".json")))
            with np.load(folder / (name + ".npz")) as samples:
                assert "".join(r["c"] for r in data) == "".join(samples["chars"])
                metrics = {
                    m: [samples[m + "_" + k] for k in ("iou", "core", "area_pp", "combined")]
                    for m in MODES
                }
                for i, row in enumerate(data):
                    row["split"] = split
                    row["real"] = gray64(255 - samples["real"][i])
                    row["scores"] = {
                        m: [round(float(r[i]), 5) for r in t] for m, t in metrics.items()
                    }
            frames[name].extend(data)
        with Frames(root, name) as unit:
            examples[name] = [unit.build("⿺辶", "雲", "spaced", i)["meta"] for i in [1, 2]]
            for e in examples[name]:
                assert e["placement"]["dots"] in (1, 2)
    stats = json.loads(read(root / "frame-test/summary.json"))["statistics"]
    write_page(
        root,
        "frames",
        dict(data=pack_json(frames), modes=list(MODES), examples=examples, stats=stats["all"]),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    run(**vars(ap.parse_args()))
