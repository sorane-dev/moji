"""Compact report of every tested method, split, font and character."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np

from kana_data import PANEL, QUERY
from kana_rules import groups
from panel_context import read_json, write
from ribbon_eye import FOLDER
from sources import ROOT, hash_of


def short(x):
    if isinstance(x, float):
        return round(x, 7)
    if isinstance(x, dict):
        return {k: short(v) for k, v in x.items()}
    if isinstance(x, list):
        return [short(v) for v in x]
    return x


def pairs(rows, split, rng):
    fam = groups(PANEL[split])
    g = np.stack([rows[v].mean(0) for v in fam])
    sample = rng.integers(len(fam), size=(6000, len(fam)))
    estimated = g[sample].mean(1)
    return dict(
        n=len(fam),
        mean=g.mean(0).tolist(),
        interval=np.quantile(estimated, [0.025, 0.975], axis=0).tolist(),
    )


def summary(root, out):
    folder = root / FOLDER
    keys = [
        "compact",
        "mixture",
        "shared",
        "mixture-marks",
        "compact-trials",
        "mixture-trials",
        "shared-report",
        "exam",
    ]
    src = {k: folder / (k + ".json") for k in keys}
    data = {k: read_json(p) for k, p in src.items()}
    report = data["shared-report"]
    exam = data["exam"]
    assert report["source"] == exam["learned"] == hash_of(folder / "shared-map.npy")
    assert data["mixture-trials"]["sha"] == data["mixture"]["sha"]
    assert exam["letters"] == QUERY
    occlusion = {}
    for model in ("compact", "mixture"):
        z = data[model + "-trials"]
        tests = {}
        for split, group in z["scores"].items():
            total = sum(g["n"] for g in group["faces"].values())
            tests[split] = dict(n=total, **group["mean"])
        occlusion[model] = tests
    readback = {}
    plans = {}
    gain = {}
    seed = 6197
    rng = np.random.default_rng(seed)
    for split in ("val", "test", "final", "extra"):
        names = PANEL[split]
        scores = exam["scores"]
        rows = [exam["pairs"][f] for f in names]
        table = {k: np.stack([entry["mean"][k] for entry in rows]) for k in ("press", "all")}
        readback[split] = dict(
            matched=sum(t["n"] for t in rows),
            available=sum(t["available"] for t in rows),
            mean={k: v.mean(0).tolist() for k, v in table.items()},
            delta=pairs(table["all"] - table["press"], split, rng),
        )
        t = np.array([[scores[f][k]["iou"] for k in ("press", "all")] for f in names])
        delta = t[:, 1] - t[:, 0]
        gain[split] = dict(
            by_face={f: row.mean(1).tolist() for f, row in zip(names, t, strict=True)},
            by_glyph=dict(zip(QUERY, t.mean(0).T.tolist(), strict=True)),
            delta=pairs(delta.mean(1), split, rng),
            releases=[
                (f, c)
                for f in names
                for c, on in zip(QUERY, scores[f]["all"]["releases"], strict=True)
                if on
            ],
        )
        if split in report["report"]:
            plans[split] = {}
            for key, sub in report["report"][split].items():
                plans[split][key] = {}
                for kind in ("long", "all"):
                    d = sub[kind]
                    plans[split][key][kind] = dict(
                        mean=d["mean"],
                        delta=d["family"],
                        available=len(names) * d["available"],
                        matched=sum(d["hit"]),
                    )
    obj = dict(
        sha={k: hash_of(p) for k, p in src.items()},
        training={
            k: {entry: v for entry, v in data[k].items() if entry not in ("history", "source")}
            for k in ["compact", "mixture", "shared"]
        },
        letters=QUERY,
        plate=exam["plate"],
        metrics=exam["metrics"],
        methods=report["methods"],
        seed=seed,
        occlusion=occlusion,
        validation=report["validation"],
        prediction=plans,
        proof=exam["summary"],
        readback=readback,
        drawing=gain,
    )
    path = out or folder / "ribbons.json"
    write(path, short(obj))
    print(path, path.stat().st_size, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    summary(**vars(p.parse_args()))
