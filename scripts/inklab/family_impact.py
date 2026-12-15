"""Pair the two laws with the same 633 designs, prints and style anchors.

Positive value = local coverage features minus omitting that feature branch.
Selection of each checkpoint is by the same protocol, not on this sample.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np
from compose_proof import read, BIZ
from metrics import interval
from sources import ROOT, hash_of, CHARS

KEYS = ("iou", "area_pp", "gap_error", "retrieve", "style_first", "merged", "lost_counter")


def main(root):
    nets = ["family", "family-blind"]
    paths = [root / (net + "-named") for net in nets]
    g, h = (read(path / "generated.json") for path in paths)
    for k in ("chars", "ids", "direct", "policy", "refs", "styles", "optics", "recipe"):
        assert g[k] == h[k]
    assert g["chars"] == CHARS["test"] and g["optics"] == hash_of(root / "family/optics.npz")
    for net, doc in zip(nets, [g, h], strict=True):
        assert doc["model"] == hash_of(root / net / "model.safetensors")
        assert read(root / (net + "-set") / "selection.json")["model"] == doc["model"]
        assert read(root / (net + "-named") / "summary.json")["main"] == "tangent"
    cfg, other = [read(root / tag / "config.json") for tag in nets]
    assert not cfg["model"]["blind"] and other["model"]["blind"]
    for k in cfg:
        if k not in ("model", "parameters"):
            assert cfg[k] == other[k], k
    inputs = {}
    layers = {}
    for face in BIZ:
        for model, file in zip(nets, paths, strict=True):
            row = read(file / "summary.json")["per_face"][face]
            for tag in ["target", "free", "full", "tangent", "guard"]:
                src = file / face / ("score-" + tag + ".npz")
                inputs[str(src.relative_to(root))] = hash_of(src)
                with np.load(src) as z:
                    layers[model, face, tag] = {k: z[k].astype(float) for k in KEYS}
                    for k in KEYS:
                        assert abs(row[tag][k] - z[k].mean()) <= 0.000001
                    if tag == "target":
                        if model == "family":
                            goal = z["ink"]
                        else:
                            assert np.array_equal(goal, z["ink"])
    results = {}
    for tag in ["tangent", "free", "full", "guard"]:
        results[tag] = {}
        for k in KEYS:
            data = np.array([[layers[model, face, tag][k] for face in BIZ] for model in nets])
            d = (data[0] - data[1]).mean(0)
            results[tag][k] = dict(
                mean=data.mean((1, 2)).tolist(),
                delta=float(d.mean()),
                ci=interval(d),
                face_delta=dict(zip(BIZ, (data[0] - data[1]).mean(1).tolist(), strict=True)),
            )
    doc = dict(models=[g["model"], h["model"]], files=inputs, results=results)
    (root / "family/paired.json").write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n")
    for k, r in results["tangent"].items():
        print(k, round(r["delta"], 5), r["ci"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    main(p.parse_args().root)
