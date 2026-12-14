"""Soft guide for new vector drawings, from the frozen tree compositor.

Training letters are seen by the compositor optimizer, but the linear
system giving its inputs has each letter's entire row deleted. These are
in-sample training features. Only new letters enter the benchmark.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from tree_inputs import Tables
from tree_model import LIFT, ink, read_model, warp_grids
from sources import ROOT, hash_of
from cool import pace


@torch.inference_mode()
def make(root, device, batch, mode):
    t = monotonic()
    tab = Tables(root, device, training=True)
    net, cfg = read_model(root, device)
    grids = warp_grids(net.bounds.cpu()).to(device)
    keys = tab.t
    lift = mode == "inverse"
    ids = tab.lift if lift else tab.usable
    folder = root / "loop-data"
    folder.mkdir(exist_ok=True, parents=True)
    dest = folder / (mode + ".npy")
    mem = np.lib.format.open_memmap(
        dest.with_suffix(".partial"),
        dtype="uint8",
        mode="w+",
        shape=(len(keys["head"]), 2, 128, 128),
    )
    print(mode, len(ids), "training", round(monotonic() - t, 2), flush=True)
    for j in range(0, len(ids), batch):
        i = ids[j : j + batch]
        if lift:
            args = (
                torch.full_like(i, LIFT),
                keys["lift"][i],
                torch.full_like(keys["whole"][i], -1),
            )
            adjustment = keys["restore"][i]
        else:
            args = (keys["head"][i], keys["tokens"][i], keys["whole"][i])
            adjustment = keys["gain"][i]
        assert not (args[2] == i[:, None]).any()
        base = tab.fetch(*args, gains=adjustment, residual=tab.residual[i])
        pred = net(*base, grids)
        mem[i.cpu().numpy()] = (ink(pred) * 255.0).round().byte().cpu().numpy()
        if j % (batch * 50) == 0:
            print(mode, j, round(monotonic() - t, 2), flush=True)
        pace(device)
    mem.flush()
    del mem
    dest.with_suffix(".partial").replace(dest)
    meta = dict(
        mode=mode,
        model=hash_of(root / "tree/model.safetensors"),
        sources=tab.version,
        ids=ids.tolist(),
        sha=hash_of(dest),
    )
    dest.with_suffix(".json").write_text(json.dumps(meta) + "\n")
    print(mode, "end", len(ids), round(monotonic() - t, 2), flush=True)


def open_guess(root, mode, verify=True):
    file = root / f"loop-data/{mode}.npy"
    meta = json.loads(file.with_suffix(".json").read_text())
    if verify:
        assert meta["sha"] == hash_of(file)
    assert meta["sources"] == hash_of(root / "tree-effects/config.json")
    assert meta["model"] == hash_of(root / "tree/model.safetensors")
    return np.load(file, mmap_mode="r"), np.array(meta["ids"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--mode", choices=["compose", "inverse"], default="compose")
    make(**vars(p.parse_args()))
