"""Check how endpoint evidence transfers from MJ to independent GJ programs.

Allow the 1/5 GJ calibration group to change operating thresholds. No training
or threshold search uses the 4/5 peer holdout or the candidate observations.
"""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from metrics import save_json
from peer_data import KEY, load
from prepare import digest
from terminal_data import dataset
from terminal_eval import (
    RATE,
    VALID,
    by_type,
    estimators,
    evidence,
    grade,
    predict,
    verify,
)
from terminal_gpu import VIEWS, cached, confirm, forecast

TREE = ("pixel", "trees")


def fingerprint(root):
    return {
        "split": verify(root),
        "peers": digest(root / "peer/manifest.json"),
        "trials": digest(root / "terminals/peer/data.json"),
        "rate": RATE,
    }


def split(root):
    masters = load(root)
    _, info, ok, _ = dataset(root, KEY)
    ids = info[:, 0].astype(int)
    cal = np.asarray([r["partition"] == "cal" for r in masters])[ids]
    cursive = np.asarray([bool(r["cursive"]) for r in masters])[ids]
    clean = np.asarray([not (r["p0"] or r["p1"]) for r in masters])[ids]
    if set(ids[cal]) & set(ids[~cal]):
        raise ValueError("leaked peer identity")
    return info, {
        "calibration": ok & cal,
        "heldout": ok & ~cal,
        "clean": ok & ~cal & clean & ~cursive,
    }


def test(root, key, scores):
    info, parts = split(root)
    folder = root / "terminals" / key
    old = read(folder / "audit.json")
    primary = old["results"][VALID]["rates"]
    locked = {}
    results = {}
    for name, keep in parts.items():
        locked[name] = by_type(scores, info, keep, primary)[0]
        results[name] = by_type(scores, info, keep, results.get("calibration"))[0]
    value = cached(root, key)["gj"]
    _, data, valid, _ = dataset(root, "gj")
    disagreements, flags = by_type(value, data, valid, results["calibration"])
    p = folder / "peers.npz"
    np.savez_compressed(p, peer=scores, gj=value, alerts=flags)
    doc = {
        "config": fingerprint(root),
        "input": digest(folder / "audit.json"),
        "model": key,
        "raw": locked,
        "adjusted": results,
        "proxies": disagreements,
        "outputs": digest(p),
        "grade": grade(results["calibration"]),
        "alerts": int(flags.sum()),
        "glyphs": len(np.unique(data[flags, 0])),
    }
    save_json(folder / "peers.json", doc)
    for group, q in (
        ("original", locked["heldout"]),
        ("calibrated", results["heldout"]),
        ("proxies", disagreements),
    ):
        print(
            key,
            group,
            doc["glyphs"],
            [
                (
                    k,
                    round(v["auc"], 4),
                    [
                        (q["recovered"], q["swapped"], q["false"], q["intact"])
                        for q in v["operating"][str(RATE)].values()
                    ],
                )
                for k, v in q.items()
            ],
            flush=True,
        )


def repeated(root):
    x, _, meta, ok = evidence(root, "train")
    models = estimators(x, meta, ok)
    for part in ("gj", KEY):
        feats, pixel, rows, use = evidence(root, part)
        scores = {"pixel": pixel, "trees": predict(models, feats, rows, use)}
        for key, values in scores.items():
            if part == "gj":
                if not np.allclose(values, cached(root, key)[part], rtol=0, atol=1e-10):
                    raise ValueError("changed tree inference")
            else:
                test(root, key, values)


def peer_results(root, key):
    base = root / "terminals" / key
    spec = read(base / "peers.json")
    path = base / "peers.npz"
    if (
        spec["input"] != digest(base / "audit.json")
        or spec["model"] != key
        or spec["config"] != fingerprint(root)
        or spec["outputs"] != digest(path)
    ):
        raise ValueError("changed peer trial")
    with np.load(path, allow_pickle=False) as f:
        return spec, f["peer"], f["gj"], f["alerts"]


def check(root, key):
    settings = confirm(root, key)
    folder = root / "terminals" / key
    selection = read(folder / "selection.json")
    doc = read(folder / "audit.json")
    if (
        selection["chosen"] != doc["data"]["epoch"]
        or doc["data"]["source"] != digest(folder / "selection.json")
        or selection["chosen"]
        != max(selection["history"], key=lambda r: r["grade"])["epoch"]
    ):
        raise ValueError("unexpected validation choice")
    _, info, _, _ = dataset(root, KEY)
    scores = forecast(root, key, KEY, info, selection["chosen"], settings)
    test(root, key, scores)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("models", nargs="+", choices=("baseline", *VIEWS))
    a = p.parse_args()
    for key in a.models:
        if key == "baseline":
            repeated(a.root)
        else:
            check(a.root, key)
