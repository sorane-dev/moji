"""Compare end-to-end outline assemblies with the same frozen IDS guide."""

import argparse
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import numpy as np

from loop_custom import bottom_up, drawing
from pieces_data import STYLES
from role_notice import notices
from sources import ROOT, hash_of
from score_loops import predictions, freeze, scores, save

ENGINES = ["outline", "optical", "counts", "guard", "spacing"]


def run(a):
    root = a.root
    t = monotonic()
    c, raw, _, recipe = predictions(root, a.split, a.style)
    base = root / ("tree-" + a.split)
    folder = (a.out or root / (a.engine + "-" + a.split)) / a.style
    folder.mkdir(exist_ok=True, parents=True)
    lib = drawing(root, a.style)
    with np.load(base / "backoff.npz") as z:
        stages, index = z["stages"], z["index"]
    assert np.array_equal(stages[index, STYLES.index(a.style)], raw)
    job = SimpleNamespace(
        units=[SimpleNamespace(**v) for v in recipe["units"]],
        dep={i: v["sources"] for i, v in enumerate(recipe["units"]) if v["sources"]},
        index=index,
    )
    print(a.style, a.engine, len(raw), len(stages), round(monotonic() - t, 2), flush=True)
    results = bottom_up(lib, job, stages, a.style, a.engine, 1.25)
    record = dict(
        style=a.style,
        split=a.split,
        book=lib.book.stamp,
        guide=recipe["sha"],
        chars="".join(c["chars"]),
        ids=c["ids"].tolist(),
        fonts={},
        notes=[],
    )
    if a.engine in ("counts", "guard"):
        record["totals"] = hash_of(root / "loop-totals" / (a.style + ".json"))
    if a.engine in ("optical", "counts", "guard", "spacing"):
        record["layout"] = hash_of(root / "body-model/config.json")
    if a.engine == "spacing":
        record["revision"] = hash_of(root / "counterform/model.safetensors")
    paper = {}
    for ch, (parts, notes) in zip(record["chars"], results, strict=True):
        copied = any(p.get("traced", False) for p in notes)
        paper[ord(ch)] = [ring for group in parts for ring in group]
        record["notes"].append(dict(traced=copied, ports=notes))
    credit = notices(root, folder)
    record["fonts"][a.engine] = freeze(folder, a.style, a.engine, paper, record, credit)
    save(folder, record)
    print(
        "coverage",
        len(paper),
        sum(v["traced"] for v in record["notes"]),
        "traced",
        round(monotonic() - t, 1),
        flush=True,
    )
    scores(a, folder)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--engine", choices=ENGINES, default="optical")
    p.add_argument("--style", choices=STYLES, required=True)
    p.add_argument("--split", choices=["val", "test", "gallery"], default="val")
    run(p.parse_args())
