"""Numerical check of contour gradients, coverage and the data boundary."""

import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
import torch

from loop_data import Corpus, Loops
from nest_batches import load
from nest_data import Data, PARTITIONS
from nest_flux import integrate, pack, raster
from nest_print import folder
from nest_tree import internal
from ids_tree import parse, write
from pieces_data import STYLES
from sources import ROOT, hash_of


def gradients(root, c, style):
    d = Loops(root, style, c)
    ids = np.arange(150) * 137
    cases = [pack(d, d.ids(i)) for i in ids]
    n = 128
    m = max(len(x) for x, _ in cases)
    xy = np.zeros((len(ids), m, 2), np.float32)
    op = np.zeros((len(ids), m), np.uint8)
    for k, (x, v) in enumerate(cases):
        xy[k, : len(x)], op[k, : len(v)] = x, v
    t = c.ink("train")[ids, d.k, :, :, 0] / 255.0
    im = integrate(xy, op, n)
    x = torch.tensor(xy, requires_grad=True)
    torch.manual_seed(50)
    w = torch.randn(len(ids), n, n)

    def render(v):
        return (raster(v, torch.tensor(op), n) * w).sum((1, 2))

    render(x).sum().backward()
    step = torch.randn_like(x) * 0.00001
    pred = (step * x.grad).sum((1, 2))
    dif = (render(x + step) - render(x - step)) / 2
    corr = float(torch.corrcoef(torch.stack([pred, dif.detach()]))[0, 1])
    mae = float(np.mean(abs(im - t)))
    assert corr > 0.99 and mae < 0.003
    return {"differential": corr, "coverage": mae}


def boundary(root, c, style):
    data = Data(root, style, c)
    f = load(data)
    keys = [c.rules.canonical(ch) for ch, _, _ in c.rows["train"]]
    assert np.all(data.target[data.records[:, 0] != 0] == 0)
    for i, record in enumerate(data.records):
        key, loc, deep, n = record[:4]
        ch = c.rows[PARTITIONS[key]][loc][0]
        expr = data.tree(i)
        banned = {c.rules.canonical(parse(write(node))) for node in internal(expr)}
        assert c.rules.canonical(ch) in banned
        assert all(keys[x // 4] not in banned for x in record[4 : 4 + n])
        if key == 0:
            assert loc not in record[4 : 4 + n] // 4
        assert np.all(f["base"][i, :n, 2:] > 0)
    report = json.loads((data.path / "division.json").read_text())
    return {"rows": len(data.records), "split": report["report"], "sources": data.config}


def summary(root):
    torch.set_num_threads(1)
    c = Corpus(root)
    record = {"corpus": c.version, "models": {}, "splits": {}}
    for style in STYLES:
        record[style] = {**gradients(root, c, style), **boundary(root, c, style)}
        print(style, record[style]["differential"], record[style]["rows"])
    names = ["base", "blind", "layout", "rigid", "ink"]
    for name in names[1:]:
        path = root / "nest" / name
        config = json.loads((path / "config.json").read_text())
        record["models"][name] = {**config, "model": hash_of(path / "model.safetensors")}
    for key in PARTITIONS[1:]:
        path = folder(root, key)
        stats = json.loads((path / "results.json").read_text())
        for name in names:
            for style in STYLES:
                file = path / (style + "-" + name)
                seal = json.loads(file.with_suffix(".json").read_text())
                if name != "base":
                    assert seal["checkpoint"] == record["models"][name]["model"]
                assert seal["otf"] == hash_of(file.with_suffix(".otf"))
                assert seal["drawing"] == hash_of(file.with_suffix(".npz"))
        record["splits"][key] = stats
    return record


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/nesting.json"))
    args = p.parse_args()
    args.out.write_text(json.dumps(summary(args.root), ensure_ascii=False, indent=1) + "\n")
