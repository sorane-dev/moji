"""Render a fixed crossed design of readings, variant spellings and seeds.
This script needs neither crops nor the independent reader.
"""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from time import monotonic

import numpy as np

from jibo_data import read
from jibo_model import METHODS, Set
from sources import ROOT, hash_of


def folder(root, split):
    return root / ("jibo-" + split)


def schedule(forms, split, each, seed, limit=0):
    # independent random streams per reading, shared among all its variants
    offset = 0 if split == "val" else 17_000_000
    v = np.arange(1, len(forms.entries) + 1, dtype=np.int64)
    if limit:
        v = v[:limit]
    v = np.repeat(v, each)
    rr = np.arange(len(v)) % each
    samples = seed + offset + forms.sound[v] * 10000 + rr
    return dict(variant=v, rep=rr, seeds=samples)


def run(root, split, methods, steps, guide, batch, device, out, model, reuse, each, seed, limit):
    start = monotonic()
    plan = Set(root, device, model)
    dest = out or folder(root, split)
    dest.mkdir(parents=True, exist_ok=True)
    if not (2 <= each <= 1000):
        raise ValueError("choose between 2 and 1000 seeds per variant")
    labels = schedule(plan.forms, split, each, seed, limit)
    common = dict(
        split=split,
        device=device,
        steps=steps,
        guide=guide,
        batch=batch,
        each=each,
        seed=seed,
        limit=limit,
        source=plan.forms.catalog["source"],
        bank=hash_of(root / "jibo/bank.npz"),
        original=hash_of(root / "modes/bank.npz"),
    )
    for key in methods:
        spec = METHODS[key]
        ckpt = (model or root / "jibo-model") if spec.trained else root / "modes"
        stamp = common | dict(
            network=hash_of(ckpt / "model.safetensors"), method=key, spec=asdict(spec)
        )
        png = dest / (key + ".npz")
        log = dest / (key + ".json")
        if reuse and png.exists() and log.exists() and read(log) == stamp | dict(sha=hash_of(png)):
            print("reuse", key, flush=True)
            continue
        v = labels["variant"]
        result = plan.generate(key, v, labels["seeds"], steps=steps, guide=guide, batch=batch)
        # Plain has no knowledge of the requested variant even implicitly.
        if key == "plain":
            _, k, r = np.unique(labels["seeds"], return_index=True, return_inverse=True)
            assert np.array_equal(result["ink"][k][r], result["ink"])
        temp = dest / ("new-" + key + ".npz")
        np.savez_compressed(temp, **labels, **result)
        temp.replace(png)
        info = stamp | dict(sha=hash_of(png))
        log.write_text(json.dumps(info, indent=1) + "\n")
        print(key, len(v), round(monotonic() - start, 2), "sec", flush=True)


def load(root, forms, split, out=None, methods=None):
    dest = out or folder(root, split)
    panel = {}
    manifest = {}
    common = None
    for name in methods or METHODS:
        path = dest / (name + ".npz")
        info = read(dest / (name + ".json"))
        assert info["split"] == split and info["method"] == name and info["sha"] == hash_of(path)
        stamp = {k: v for k, v in info.items() if k not in ("network", "method", "spec", "sha")}
        assert (
            info["bank"] == hash_of(root / "jibo/bank.npz")
            and info["source"] == forms.catalog["source"]
        )
        if common is None:
            common = stamp
        else:
            assert stamp == common
        with np.load(path) as z:
            panel[name] = dict(z)
        for k, v in schedule(forms, split, info["each"], info["seed"], info["limit"]).items():
            assert np.array_equal(panel[name][k], v)
        manifest[name] = info
    return manifest, panel


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--methods", nargs="+", choices=list(METHODS), default=list(METHODS))
    p.add_argument("--steps", type=int, default=18)
    p.add_argument("--each", type=int, default=16)
    p.add_argument("--seed", type=int, default=7_103_909)
    p.add_argument("--guide", type=float, default=1.65)
    p.add_argument("--batch", type=int, default=72)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", type=Path)
    p.add_argument("--model", type=Path)
    p.add_argument("--reuse", action="store_true")
    run(**vars(p.parse_args()))
