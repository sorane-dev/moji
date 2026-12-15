"""Predict displacements in absent styles and compile a compact field."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
import torch

from blocks import load_weights
from sources import ROOT, hash_of
from panel_context import read_json, write
from train_terms import Edit, VARIANTS, SCALE, load, indices
from term_data import DOMAIN, TRAIN, VALID, QUERY, CHANNELS


def residual(q, mask):
    return q - (q * mask).sum(1, keepdims=True) / mask.sum(1, keepdims=True)


def review(v, y, w, sel):
    p, e, a = v[sel], y[sel], w[sel, :, None, None]
    c = residual(p, a)
    loss = ((c - e) ** 2 * a).sum((1, 3)) / a.sum(1).reshape(-1, 1)
    spread = (e**2 * a).sum((1, 3)) / a.sum(1).reshape(-1, 1)
    return (1.0 - loss.sum(0) / spread.sum(0)).tolist()


def evaluate(pred, data, chars):
    y = data["y"]
    w = data["mask"]
    sel = indices(data["letter"], chars)
    st = data["tip"][sel] > 0.5
    return {
        key: review(pred, y, w, sub)
        for key, sub in [("all", sel), ("tip", sel[st]), ("body", sel[~st])]
    }


@torch.inference_mode()
def infer(root, data, key):
    path = root / DOMAIN / key
    meta = read_json(path / "config.json")
    assert meta["source"] == hash_of(root / DOMAIN / "examples.json")
    assert meta["variant"] == list(VARIANTS[key]) and meta["scale"] == SCALE.tolist()
    model = load_weights(Edit(**meta["architecture"]), path / "model.safetensors", "cpu")
    x = load(root, key)[0]
    v = torch.cat([model(t) for t in torch.from_numpy(x).split(512)]).numpy() * SCALE[:, None]
    if VARIANTS[key][1]:
        n = data["axis"]
        m = np.stack([n, np.column_stack((-n[:, 1], n[:, 0]))], axis=1)
        v = np.einsum("nfsk,nku->nfsu", v, m)
    valid = evaluate(v, data, VALID)
    best = read_json(path / "best.json")
    assert np.max(np.abs(np.array(best["all"]) - valid["all"])) < 1e-4
    return v.astype(float), dict(
        source=hash_of(path / "model.safetensors"),
        step=best["step"],
        score=best["score"],
        validation=valid,
        query=evaluate(v, data, QUERY),
    )


def compress(data, v, rank):
    style = v.shape[1]
    delta = v - v.mean(1, keepdims=True)
    # Select the shared style subspace using the training letters alone.
    train = indices(data["letter"], TRAIN)
    p = (delta[train] / SCALE[:, None]).transpose(1, 0, 2, 3).reshape(style, -1)
    eigen, basis = np.linalg.eigh(p @ p.T)
    coef = basis[:, -rank:][:, ::-1].copy()
    component = np.einsum("nfsk,fr->nrsk", delta, coef)
    unit = np.abs(component).max(axis=(0, 3), keepdims=True).clip(0.001) / 32760.0
    code = np.rint(component / unit).astype("<i2")
    approx = np.einsum("nrsk,fr->nfsk", code * unit, coef)
    variation = float(eigen[-rank:].sum() / eigen.sum())
    return dict(unit=unit, axes=code, weights=coef), approx, variation


def build(root, keys, rank):
    folder = root / DOMAIN
    info = read_json(folder / "examples.json")
    with np.load(folder / "examples.npz") as z:
        data = dict(z)
    runs = {}
    estimates = []
    for key in keys:
        y, note = infer(root, data, key)
        print(
            key,
            "val",
            round(note["score"], 4),
            "query",
            np.round(note["query"]["all"], 4),
            "tip",
            np.round(note["query"]["tip"], 4),
            flush=True,
        )
        estimates.append(y)
        runs[key] = note
    choice = max(keys, key=lambda k: runs[k]["score"])
    model = estimates[keys.index(choice)]
    result, approx, variation = compress(data, model, rank)
    source = folder / "motion.npz"
    np.savez_compressed(source, **result, handles=data["scale"])
    note = dict(
        runs=runs,
        choice=choice,
        rank=rank,
        retained=variation,
        query=evaluate(approx, data, QUERY),
        validation=evaluate(approx, data, VALID),
        motion=hash_of(source),
        features=hash_of(folder / "examples.json"),
        sources=info["source"],
        channels=CHANNELS,
    )
    print(
        "stored",
        choice,
        rank,
        variation,
        source.stat().st_size,
        np.round(note["query"]["all"], 4),
        flush=True,
    )
    write(folder / "motion.json", note)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--kinds", choices=list(VARIANTS), nargs="+", default=list(VARIANTS))
    p.add_argument("--rank", type=int, default=10)
    a = p.parse_args()
    torch.set_num_threads(2)
    build(a.root, a.kinds, a.rank)
