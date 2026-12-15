"""Generate complete predetermined strips before inspecting their readings.

The alternate uses an unchanged seed, rhythm, neighbouring layouts, and
join decisions. A second query path predicts forms from text and examples
on other pages. Profiles are never used in the explicit spelling arm.
"""

from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path
from time import monotonic

import numpy as np

from jibo_data import read
from linked_data import load
from linked_ink import CHOICES, Linked
from sources import ROOT, hash_of

TREATMENTS = {"specified": "v", "changed": "alt", "predicted": "inferred", "frequent": "common"}


def folder(root, split):
    return root / ("linked-" + split)


def artifact(base, n, kind, method):
    return base / f"{n}-{kind}-{method}.npz"


def verified(file, query):
    meta = read(file.with_suffix(".json"))
    if meta["hash"] != hash_of(file) or query != meta["recipe"]["query"]:
        raise ValueError(f"記録の対応が異なります {file.name}")
    with np.load(file) as z:
        return dict(z), meta


def run(a):
    root = a.root
    t = monotonic()
    model = Linked(root, a.device, a.model)
    out = a.out or folder(root, a.split)
    out.mkdir(exist_ok=True, parents=True)
    for n in a.lengths:
        data, db = load(root, a.split, n)
        ids = np.arange(len(data["y"]))
        if a.cut:
            ids = ids[: a.cut]
        y = data["y"][ids]
        q = data["seeds"][ids]
        batch = max(1, a.batch // n)
        for method in a.methods:
            spec = CHOICES[method]
            model.network(spec.paint)
            model.planner(spec.planner)
            names = [
                "bank",
                spec.paint,
                "column-plan" if spec.planner != "forms" else "linked-plan",
            ]
            for kind in a.conditions:
                stamps = {k: model.hashes[k] for k in names}
                record = dict(
                    query=db["query"],
                    model=stamps,
                    spec=asdict(spec),
                    guide=a.guide,
                    steps=a.steps,
                    n=n,
                    condition=kind,
                    method=method,
                    split=a.split,
                    count=len(y),
                    device=a.device,
                    batch=batch,
                )
                keep = None
                if kind == "changed":
                    src = artifact(out, n, "specified", method)
                    first, cfg = verified(src, db["query"])
                    assert cfg["recipe"] == record | dict(condition="specified")
                    assert np.array_equal(first["keys"], ids)
                    record["pair"] = cfg["hash"]
                    keep = first["tags"]
                v = data[TREATMENTS[kind]][ids]
                path = artifact(out, n, kind, method)
                manifest = path.with_suffix(".json")
                if a.reuse and path.exists() and manifest.exists():
                    old = read(manifest)
                    if old["recipe"] == record and hash_of(path) == old["hash"]:
                        print("reuse", path.name, flush=True)
                        continue
                parts = []
                for i in range(0, len(y), batch):
                    pick = slice(i, i + batch)
                    controls = None
                    if keep is not None:
                        controls = keep[pick], v[pick] != data["v"][ids[pick]]
                    pred = model.generate(
                        spec, y[pick], v[pick], q[pick], steps=a.steps, guide=a.guide, keep=controls
                    )
                    parts.append({k: pred[k] for k in ("ink", "tags", "pitch")})
                    if (i // batch) % 18 == 0:
                        print(
                            path.stem,
                            min(i + batch, len(y)),
                            len(y),
                            round(monotonic() - t, 1),
                            flush=True,
                        )
                outdata = {k: np.concatenate([r[k] for r in parts]) for k in parts[0]}
                if keep is not None:
                    diff = outdata["tags"] != keep
                    assert not diff[:, :, [0, 2, 3]].any()
                    assert not diff[:, :, 1][v == data["v"][ids]].any()
                    assert np.array_equal(outdata["pitch"], first["pitch"])
                tmp = path.with_name(path.stem + "-partial.npz")
                np.savez_compressed(tmp, keys=ids, requested=v, **outdata)
                tmp.replace(path)
                meta = dict(recipe=record, hash=hash_of(path))
                manifest.write_text(json.dumps(meta, indent=1) + "\n")
                print("wrote", path.name, round(monotonic() - t, 1), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--out", type=Path)
    p.add_argument("--model", type=Path)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--lengths", nargs="+", type=int, choices=[4, 8], default=[4, 8])
    p.add_argument(
        "--methods", nargs="+", choices=list(CHOICES), default=["calm", "prefer", "charts", "clear"]
    )
    p.add_argument(
        "--conditions", nargs="+", choices=list(TREATMENTS), default=["specified", "changed"]
    )
    p.add_argument("--guide", type=float, default=1.55)
    p.add_argument("--steps", type=int, default=20)
    p.add_argument("--batch", type=int, default=80)
    p.add_argument("--cut", type=int, default=0)
    p.add_argument("--reuse", action="store_true")
    a = p.parse_args()
    if (a.cut or a.model) and not a.out:
        p.error("supply an output path for an experimental run")
    run(a)
