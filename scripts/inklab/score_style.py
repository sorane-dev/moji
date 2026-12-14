"""Check whether the generated script fits its source collection.

A separate, frozen network trained on 40 other cuts encodes local texture
statistics. The 17 prototypes have 32 *different* characters and are not
used by any generator. Only the two content anchors were in its training.
"""

import argparse
from pathlib import Path
import json
import time

import numpy as np
import torch

from blocks import load_weights
from legacy import FONTS
from metrics import interval
from print_data import CHARS, REF, indices, matrix
from sources import ROOT, FACES, hash_of
from style_rank import GALLERY, Reader, features, common, prototypes, unit


def select(root):
    # Use the same characters in every row of the gallery. Exclude test chars
    # and all support letters. Keep the gallery seed fixed across methods.
    text = common(root, GALLERY, CHARS["train"])
    g = np.random.default_rng(4144)
    sample = "".join(g.choice(list(text), 32, replace=False))
    assert not set(sample) & set(CHARS["test"] + REF + CHARS["val"])
    return sample


def candidates(root, name, split, ids):
    idx = indices(ids)
    target = matrix(root, name)[idx, ..., 0]
    output = {"target": target}
    if name in FONTS:
        with np.load(root / "fused-test" / (name + ".npz")) as z:
            assert np.array_equal(z["target"], target)
            for key in ("parts", "uniform", "ink", "fused", "legacy", "intact"):
                output[key] = z[key]
    else:
        with np.load(root / ("press-proof-" + split) / (name + ".npz")) as z:
            choose = [z["idx"].tolist().index(i) for i in idx]
            output["intact"] = z["budget"][choose]
    if name in FONTS:
        with np.load(root / ("press-proof-" + split) / (name + ".npz")) as z:
            choose = [z["idx"].tolist().index(i) for i in idx]
            output["overlap"] = z["overlap"][choose]
    with np.load(root / ("press-" + split) / (name + ".npz")) as z:
        choose = [z["idx"].tolist().index(i) for i in idx]
        for key in ("anchor", "calibrated", "refined"):
            output[key] = z[key][choose]
    return output


def outcomes(scores, j):
    top = scores.argmax(1)
    target = scores[:, j]
    alt = scores.copy()
    alt[:, j] = -2
    return dict(
        first=top == j,
        top3=np.sum(scores > target[:, None], 1) < 3,
        similarity=target,
        margin=target - alt.max(1),
        winner=top,
    )


def report(matrix, j):
    r = outcomes(matrix, j)
    return {k: float(v.mean()) for k, v in r.items() if k != "winner"} | {
        "frequencies": np.bincount(r["winner"], minlength=matrix.shape[1]).tolist()
    }


def measure(net, protos, frames, j):
    out = {}
    result = {}
    for name, images in frames.items():
        f = features(net, images)
        # One letter, or a sequence of eight letters in the same cut.
        v = f @ protos.T
        out[name + "_cos"] = v
        k = len(images) // 8
        z = unit(f[: 8 * k].reshape(k, 8, -1).mean(1)) @ protos.T
        result[name] = dict(letter=report(v, j), line=report(z, j))
        for key, val in outcomes(v, j).items():
            out[name + "_" + key] = val
    return result, out


def summarize(group, names, folder):
    result = {}
    methods = set.intersection(*(set(group[k]["metrics"]) for k in names))
    for method in sorted(methods):
        info = {}
        for mode in ["letter", "line"]:
            entries = [group[k]["metrics"][method][mode] for k in names]
            row = {
                m: float(np.mean([v[m] for v in entries]))
                for m in ("first", "top3", "similarity", "margin")
            }
            counts = np.sum(np.array([v["frequencies"] for v in entries]), 0)
            row["frequencies"] = {k: int(n) for k, n in zip(GALLERY, counts, strict=True)}
            row["total"] = int(counts.sum())
            info[mode] = row
        result[method] = info
    paired = {}
    if "fused" in methods:
        for m in ["legacy", "uniform", "intact", "target"]:
            for key in ["first", "similarity", "margin"]:
                table = []
                for name in names:
                    with np.load(folder / (name + ".npz")) as v:
                        delta = v["fused_" + key].astype(float) - v[m + "_" + key]
                        table.append(delta)
                values = np.mean(table, 0)
                paired[m + "_" + key] = dict(delta=float(values.mean()), ci95=interval(values))
    return dict(methods=result, paired=paired)


def run(root, reuse):
    folder = root / "style-audit"
    folder.mkdir(exist_ok=True)
    file = root / "style-rank/model.safetensors"
    config = json.loads((root / "style-rank/config.json").read_text())
    assert not set(config["faces"]) & set(FACES["test"] + FACES["final"])
    net = load_weights(Reader(), file, "cpu").to(memory_format=torch.channels_last)
    gallery = select(root)
    query = json.loads((root / "fused-test/summary.json").read_text())["chars"]
    start = time.monotonic()
    proto = prototypes(net, root, GALLERY, gallery)
    result = {}
    for part in ("test", "final"):
        for name in FACES[part]:
            chars = common(root, [name], query)
            if name in FONTS:
                assert chars == query
            dest = folder / (name + ".json")
            stamp = hash_of(file)
            row = json.loads(dest.read_text()) if dest.exists() and reuse else {}
            if row.get("probe") != stamp or row.get("gallery") != gallery:
                frames = candidates(root, name, part, chars)
                predictions, raw = measure(net, proto, frames, GALLERY.index(name))
                row = dict(
                    name=name, n=len(chars), metrics=predictions, probe=stamp, gallery=gallery
                )
                np.savez_compressed(folder / (name + ".npz"), chars=np.array(list(chars)), **raw)
                dest.write_text(json.dumps(row, indent=1, ensure_ascii=False) + "\n")
            result[name] = row
            print(
                name,
                {k: round(v["letter"]["first"], 3) for k, v in row["metrics"].items()},
                round(time.monotonic() - start),
                flush=True,
            )
    summary = {
        k: summarize(result, names, folder)
        for k, names in [("biz", FONTS), ("all", FACES["test"] + FACES["final"])]
    }
    (folder / "summary.json").write_text(
        json.dumps(
            dict(gallery=gallery, cuts=GALLERY, sets=summary, faces=result),
            ensure_ascii=False,
            indent=1,
        )
        + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--reuse", action="store_true")
    run(**vars(p.parse_args()))
