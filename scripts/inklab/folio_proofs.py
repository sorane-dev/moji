"""Seal all predictions and their inputs before opening evaluation crops."""

import argparse
from dataclasses import asdict
from pathlib import Path
import json
from time import monotonic

import numpy as np

from folio_data import ROOT, folder, load, read
from folio_basis import Brush
from folio_controls import PRESETS, induced, warp
from sources import hash_of


def path(root, split):
    return root / ("folio-" + split)


def engine(root, split, methods, steps, guide, rounds, batch, device, out, model, reuse, short):
    start = monotonic()
    data, cfg = load(root, split)
    output = out or path(root, split)
    output.mkdir(parents=True, exist_ok=True)
    brush = Brush(root, device)
    keys = np.arange(len(data["y"]))
    if short:
        keys = keys[(data["kind"] == 0) & (data["rep"] < short)]
    book, y, seed = (data[k][keys] for k in ("book", "y", "seeds"))
    ref = cfg["hashes"]["question"]
    stamp = dict(
        split=split,
        steps=steps,
        guide=guide,
        rounds=rounds,
        short=short,
        ref=ref,
        backend=device,
        brush=hash_of(root / "modes/model.safetensors"),
        bank=hash_of(root / "modes/bank.npz"),
        style=hash_of(folder(root) / "palette.npz"),
    )
    network = None
    codes = {}
    log = {}
    for name in methods:
        dest = output / (name + ".npz")
        source = output / (name + ".json")
        spec = PRESETS[name]
        meta = stamp | dict(treatment=asdict(spec))
        if spec.estimator == "trained":
            from folio_model import restore

            network_file = model or root / "folio-flow"
            if network is None:
                network = restore(network_file, device)
            meta.update(network=hash_of(network_file / "model.safetensors"))
        if reuse and dest.exists() and source.exists():
            old = read(source)
            if old["config"] == meta and old["sha"] == hash_of(dest):
                log[name] = hash_of(source)
                print("reuse", name, flush=True)
                continue
        idx = data["order"][: spec.take]
        if spec.take == 16:
            idx = np.arange(16)
        sy, x = data["sy"][idx], data["x"][:, idx]
        code_key = spec.estimator, spec.take
        net, info = induced(brush, spec, x, sy, rounds, network, codes.get(code_key))
        if spec.estimator == "invert":
            codes[code_key] = info["code"] / spec.amount
        modes = brush.layout.select(y, seed, info["weight"][book], spec.ratio)
        codes_per_sample = info["code"][book]
        if spec.geometric:
            control = output / "neutral.npz"
            assert read(control.with_suffix(".json"))["config"] == stamp | dict(
                treatment=asdict(PRESETS["neutral"])
            )
            with np.load(control) as z:
                assert np.array_equal(z["modes"], modes)
                ink = np.stack(
                    [warp(pic, w) for pic, w in zip(z["ink"], info["controls"][book], strict=True)]
                )
        else:
            # All seven books use the same noise within matched trials.
            # Identical requests are calculated once, then broadcast.
            tasks = np.column_stack(
                (seed, y, modes, np.zeros_like(book) if spec.estimator == "none" else book)
            )
            _, i, inv = np.unique(tasks, axis=0, return_index=True, return_inverse=True)
            print(name, len(tasks), "distinct", len(i), flush=True)
            partial = []
            for k in range(0, len(i), batch * 6):
                j = i[k : k + batch * 6]
                partial.append(
                    brush.predict(
                        net, y[j], seed[j], modes[j], codes_per_sample[j], steps, guide, batch
                    )
                )
                if k % (batch * 12) == 0:
                    print(name, k + len(j), round(monotonic() - start, 1), flush=True)
            ink = np.concatenate(partial)[inv.reshape(-1)]
        tmp = output / (name + "-temporary.npz")
        np.savez_compressed(tmp, keys=keys, ink=ink, modes=modes, index=idx, **info)
        tmp.replace(dest)
        source.write_text(
            json.dumps(dict(config=meta, sha=hash_of(dest)), ensure_ascii=False, indent=1) + "\n"
        )
        log[name] = hash_of(source)
        print(name, len(ink), round(monotonic() - start, 1), flush=True)
    (output / "ready.json").write_text(json.dumps(log, indent=1) + "\n")


def checked(root, split, out=None):
    d = out or path(root, split)
    files = read(d / "ready.json")
    data, meta = load(root, split)
    cast = {}
    records = {}
    for name, digest in files.items():
        file = d / (name + ".json")
        assert hash_of(file) == digest
        spec = read(file)
        assert meta["hashes"]["question"] == spec["config"]["ref"]
        f = file.with_suffix(".npz")
        assert hash_of(f) == spec["sha"]
        with np.load(f) as z:
            cast[name] = dict(z)
        records[name] = spec
    return cast, records


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["test", "val"], default="val")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--steps", type=int, default=18)
    p.add_argument("--guide", type=float, default=1.55)
    p.add_argument("--batch", type=int, default=56)
    p.add_argument("--rounds", type=int, default=144)
    p.add_argument("--short", type=int, default=0)
    p.add_argument("--out", type=Path)
    p.add_argument("--model", type=Path)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--methods", choices=tuple(PRESETS), nargs="+", default=list(PRESETS))
    a = p.parse_args()
    if (a.short or a.model) and not a.out:
        p.error("--out is needed for experimental proofs")
    engine(**vars(a))
