"""Seal static designs and pre-edit contact probabilities before scoring."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
import json
from pathlib import Path
from time import monotonic
import numpy as np
import torch

from cubic import build_otf
from cut_design import SETS, family
from cut_infer import load_panel
from cut_space import angular
from elastic_curves import Contours, polygon
from fontout import credits
from print_data import REF
from score_cut import title
from section_holdout import read, location
from select_sections import Workshop, reduced, choose, TRIALS, CONTRAST
from sources import ROOT, fonts, hash_of

CALLS = ["brush", "full", "plain", "fullref", "plainref", "both"]
REFERENCE = [
    "freetype",
    "safe",
    "blind",
    "adapt",
    "airref",
    "broad",
    "soft",
    "normal",
    "together",
    "connect",
    "stripes",
    "blindwidth",
    "blindair",
    *CONTRAST,
]


def selected(root):
    p = root / "stroke-model/validation.json"
    cfg = json.loads(p.read_text())
    assert cfg["limit"] == 0 and cfg["selected"] == choose(cfg["scores"])
    assert cfg["choices"] == {k: asdict(v) for k, v in TRIALS.items()}
    for k, sha in cfg["networks"].items():
        assert hash_of(root / k / "model.safetensors") == sha
    return cfg["selected"], hash_of(p), cfg["networks"]


def movements(it, step, check):
    x = it["x"].astype(float)
    q = x + step
    t = it["adj"][:, 1]
    orig = x[t] - x
    z = np.rint(q / 0.128)
    dx = z[t] - z
    reverse = ((orig * dx).sum(-1) < 0.0) & (np.linalg.norm(dx, axis=1) * 0.128 > 0.25)
    moved = (orig == 0) & (dx != 0)
    erase = (orig != 0).any(1) & (dx == 0).all(1)
    if check and (moved.any() or (orig * dx < 0.0).any()):
        raise ValueError("signed order changed")
    joins, bad = angular(x, it["adj"], it["geo"][:, 0] > 0, z * 0.128)
    return q, [int(reverse.sum()), int(moved.sum()), int(erase.sum()), joins, bad]


def generate(job):
    o, grp, split = job
    root = o.root
    torch.set_num_threads(1)
    src, dst, *_ = family(grp)
    if split == "verify":
        recommended, sha, models = "together", "", {}
    else:
        recommended, sha, models = selected(root)
    names = list(dict.fromkeys(o.methods + [recommended]))
    folder = (o.out or root / "section-proof") / split / grp
    folder.mkdir(parents=True, exist_ok=True)
    files = fonts(root)
    credit = credits([files[src], files[dst]], folder / "Sources")
    p = read(root, grp, o.limit) if split == "extra" else reduced(load_panel(root, grp, o.limit))
    assert not set(REF) & set(p.chars)
    graph = []
    regular = []

    def append(g):
        q = g.links
        regular.append(q.source)
        graph.append(np.column_stack([q.pair, *[g.calls(k) for k in CALLS]]))

    tick = monotonic()
    workshop = Workshop(root)
    steps = []
    for i, row in enumerate(workshop.complete(p, dst, names, check=True, record=append), 1):
        steps.append(row)
        if i % 500 == 0:
            print(split, grp, i, round(monotonic() - tick, 2), flush=True)
    print(split, grp, "moving", len(steps), round(monotonic() - tick, 2), flush=True)
    inputs = folder / "source.npz"
    np.savez_compressed(
        inputs,
        regular=np.stack(regular),
        links=np.vstack(graph),
        size=np.array([len(z) for z in graph]),
        calls=CALLS,
        style=p.supports[dst]["kanji"],
    )
    details = dict(
        family=grp,
        split=split,
        chars=p.chars,
        src=src,
        dst=dst,
        source=p.source,
        goal=hash_of(files[dst]),
        models=models,
        support=REF,
        selected=recommended,
        validation=sha,
        observations=hash_of(inputs),
        methods={},
        contrasts={k: asdict(v) for k, v in CONTRAST.items()},
    )
    if split == "extra":
        details.update(cache=hash_of(location(root, grp)))
    face = Contours(files[src])
    forms = []
    for it, c in zip(p.items, p.chars, strict=True):
        paths = face.get(c)
        x, *_, take = polygon(paths)
        assert abs(x - it["x"]).max() < 1.0e-4
        forms.append((paths, take))
    face.close()
    for k in names:
        shapes = {}
        audit = []
        for c, it, (paths, take), move in zip(p.chars, p.items, forms, steps, strict=True):
            q, trace = movements(it, move[k], k != "freetype")
            shapes[ord(c)] = [(cmd, q[ix]) for (cmd, _), ix in zip(paths, take, strict=True)]
            audit.append(trace)
        otf = folder / (k + ".otf")
        file = folder / (k + ".npy")
        np.save(file, np.array(audit, dtype=np.int32))
        otf.write_bytes(build_otf(shapes, title(grp, k), credit, preserve=True))
        details["methods"][k] = dict(otf=hash_of(otf), trace=hash_of(file))
        print(split, grp, k, len(shapes), round(monotonic() - tick, 2), flush=True)
    (folder / "manifest.json").write_text(json.dumps(details, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", type=Path)
    p.add_argument("--methods", nargs="+", default=REFERENCE)
    p.add_argument(
        "--split", nargs="+", choices=["verify", "test", "extra"], default=["extra", "test"]
    )
    p.add_argument("--family", nargs="+", choices=SETS["test"])
    a = p.parse_args()
    if (a.limit or "verify" in a.split) and not a.out:
        p.error("use --out for smoke test")
    todo = [
        (a, g, k)
        for k in a.split
        for g in (["MPLUS1p"] if k == "verify" else (a.family or SETS["test"]))
    ]
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        list(pool.map(generate, todo))
