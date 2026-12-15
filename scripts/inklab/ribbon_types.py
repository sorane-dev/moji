"""Read the existing design assistant's output under the same conditions."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np

from kana_data import names, SEQUENCE, HIRA, KATA, positions
from proof_bank import Inventory
from ribbon_archive import measure
from ribbon_eye import FOLDER, Guide, network
from ribbon_families import align
from ribbon_traits import Marks
from sources import ROOT


def raster(row, x, n=128):
    from elastic_curves import render

    return render(
        x.reshape(-1, 2),
        np.tile(np.array([1, 2, 2], np.uint8), len(x)),
        (np.cumsum(row["r"]) * 3 - 1).astype(np.int16),
        n,
    )


def drawings(root, f):
    archive = Inventory(root / ("proof-extra" if f in positions("extra") else ""))
    return {
        r["c"]: (r, x)
        for r, x in archive.read(names()[f])
        if r["role"] == "base" and r["c"] in HIRA + KATA
    }


def study(root, model):
    import cv2
    import torch

    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    guide = Guide(root)
    net = network(root, model)
    m = Marks(root, model)
    keys = []
    shapes = []
    for f in np.concatenate([positions(k) for k in ("val", "test", "final", "extra")]):
        pages = drawings(root, f)
        assert len(pages) == 92
        ink = [raster(*pages[c]) for c in HIRA + KATA]
        for i, j, t in measure(guide, net, ink):
            keys.append([f, SEQUENCE.index((HIRA + KATA)[i]), j])
            shapes.append(t.features())
    values = np.array(shapes)
    assignment = align(m.table, np.array(keys), values, np.arange(len(names())))
    avail = assignment >= 0
    np.savez_compressed(
        root / FOLDER / (model + "-base.npz"),
        seen=avail,
        raw=np.where(avail[:, :, None], values[assignment], 0),
    )
    print("read", len(keys), "assigned", int(avail.sum()), flush=True)


def basic(root, model="mixture"):
    with np.load(root / FOLDER / (model + "-base.npz")) as f:
        return f["seen"], f["raw"]


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", default="mixture")
    study(**vars(p.parse_args()))
