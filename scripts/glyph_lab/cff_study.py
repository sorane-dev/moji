"""Choose a one-image sampling model on paired, radical-held-out Noto faces.

The selection operates on unseen glyphs of the training typefaces. Outline
quality on the independent test split is scored separately by foreign_outline.
"""

import argparse
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import freetype as ft
import numpy as np
import torch
from cell_net import forecast
from cff_cells import FAMILIES, STYLES, UNITS, load, path, rows_for
from comparison import read
from confidence import evaluate
from fusion_study import fit, seed
from grid_profile import classify
from large_input import QUERY, SIDE
from large_input_fit import impose
from large_input_net import Reader
from large_input_study import frozen as previous
from metrics import save_json
from polish import likeness
from prepare import digest
from scale_data import teach

OPTIONS = ("prior", "adapted", "regressor", "mix", "guarded", "near")
WIDTH = 20
BLOCK = 24


def config(root):
    return {
        "previous": previous(root),
        "units": UNITS,
        "profile": digest(root / "cff/profile.json"),
        "levels": list(QUERY),
        "options": list(OPTIONS),
        "block": BLOCK,
        "band": WIDTH,
        "models": {str(s): digest(path(root, s).with_suffix(".json")) for s in QUERY},
        "fusion": digest(root / "fusion/selection.json"),
    }


def frozen(root):
    info = read(root / "cff/selection.json")
    if info["policy"] != config(root) or any(
        info["choice"][str(s)]
        != min(OPTIONS, key=lambda k: info["scores"][str(s)][k]["grade"])
        for s in QUERY
    ):
        raise ValueError("inconsistent sampling model")
    return info["choice"]


def candidates(net, prior, raw, s):
    z = forecast([net], raw, s, WIDTH, units=UNITS)
    gray = np.rint(z[0] + 127.5).clip(0, 255).astype(np.uint8)
    adapted = z[1:].mean(0)
    original, mono = prior.outputs(raw, s)
    a = adapted.clip(-15.0, 15.0)
    return {
        "prior": impose(mono, original),
        "adapted": impose(gray, a),
        "regressor": impose(gray, z[0]),
        "mix": impose(gray, 0.75 * a + 0.25 * original),
        "guarded": impose(gray, np.where(np.abs(a) < 1.0, 0.5 * a + 0.5 * original, a)),
        "near": impose(gray, np.where(np.abs(original) > 7, original, a)),
    }


def compare_views(target, guess):
    error = evaluate(guess.astype(np.float32) - 127.5, target)
    delta = (guess >= 128) != (target >= 128)
    return {
        "size": len(target),
        "changed": int(error[:, 0].sum()),
        "lost": int(error[:, 1].sum()),
        "pixels": int(delta.sum()),
        "iou": float(likeness(target, guess).mean()),
    }


def select(root):
    started = monotonic()
    rows, _ = rows_for(root, "validation")
    docs = {}
    best = {}
    examples = []
    prior = Reader(root)
    for family in FAMILIES["noto"]:
        face = ft.Face(str(family), index=0)
        data = SimpleNamespace(
            face=face, gids=[face.get_char_index(r["codepoint"]) for r in rows]
        )
        examples.append((data, teach(data, SIDE)))
    for s in QUERY:
        model = load(root, s)
        outcomes = {k: {} for k in OPTIONS}
        for style, (source, images) in zip(STYLES, examples, strict=True):
            reference = teach(source, s)
            values = [
                candidates(model, prior, images[j : j + BLOCK], s)
                for j in range(0, len(images), BLOCK)
            ]
            for key in OPTIONS:
                predicted = np.concatenate([x[key] for x in values])
                outcomes[key][style] = compare_views(reference, predicted)
        for entry in outcomes.values():
            entry["grade"] = sum(
                t["changed"] + 4 * t["lost"] + 0.005 * t["pixels"] + 10 * (1 - t["iou"])
                for t in entry.values()
            )
        docs[str(s)] = outcomes
        key = min(OPTIONS, key=lambda k: outcomes[k]["grade"])
        best[str(s)] = key
        print(
            s,
            key,
            {k: [v[style]["changed"] for style in STYLES] for k, v in outcomes.items()},
            round(monotonic() - started, 2),
            flush=True,
        )
    p = root / "cff/selection.json"
    info = {
        "policy": config(root),
        "choice": best,
        "scores": docs,
        "winner": "noto1",
        "inputs": [SIDE],
    }
    if p.exists() and read(p) != info:
        raise ValueError("frozen CFF model changed")
    save_json(p, info)
    print(frozen(root), flush=True)


def estimate(root, raw):
    choice = frozen(root)
    if raw.dtype != np.uint8 or raw.shape[1:] != (SIDE, SIDE) or not len(raw):
        raise ValueError("expected one 512 mask per glyph")
    prior = Reader(root)
    predicted = {}
    for s in QUERY:
        values = []
        method = choice[str(s)]
        net = load(root, s)
        for j in range(0, len(raw), BLOCK):
            x = raw[j : j + BLOCK]
            if method == "prior":
                odds, gray = prior.outputs(x, s)
                values.append(impose(gray, odds))
            elif method in ("adapted", "regressor"):
                z = forecast([net], x, s, WIDTH, units=UNITS)
                gray = np.rint(z[0] + 127.5).clip(0, 255).astype(np.uint8)
                values.append(
                    impose(gray, z[0] if method == "regressor" else z[1:].mean(0))
                )
            else:
                values.append(candidates(net, prior, x, s)[method])
        predicted[s] = np.concatenate(values)
    return predicted


def infer(root, raw, *, automatic=False):
    from fusion_study import request
    from grid_profile import CUTOFF

    probs = classify(root, raw) if automatic else np.ones(len(raw))
    use = probs >= CUTOFF
    result = {s: np.empty((len(raw), s, s), np.uint8) for s in QUERY}
    for mask in (use, ~use):
        if not np.any(mask):
            continue
        planes = (
            estimate(root, raw[mask]) if mask is use else request(root, raw[mask])[0]
        )
        for s in QUERY:
            result[s][mask] = planes[s]
    return result, probs


def project(root, raw, *, automatic=False, workers=2):
    estimates, prob = infer(root, raw, automatic=automatic)
    initial = seed(root, raw, workers)
    return (*fit(initial, estimates, [{SIDE: v} for v in raw]), prob)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    a = p.parse_args()
    torch.set_num_threads(1)
    select(a.root)
