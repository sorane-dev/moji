"""Infer which of two known sampling conventions produced each 512 PNG.

The training set contains matched codepoints from MJ and the two Noto faces.
It never uses a filename, glyph code, size hint or other item in the batch.
Only straight-run and partial-coverage statistics enter a logistic classifier.
"""

import argparse
from pathlib import Path
from types import SimpleNamespace

import freetype as ft
import numpy as np
from cff_cells import SIDE, STYLES, rows_for
from comparison import read
from highres import IPAMJ
from metrics import save_json
from natural import FAMILIES
from prepare import digest
from qa_data import load as cohort
from scale_data import teach

COUNT = 2048
CHUNK = 24
CUTOFF = 0.90


def histogram(raw):
    if raw.ndim != 3 or raw.dtype != np.uint8:
        raise ValueError("expected masks")
    n = len(raw)
    core = raw[:, 1:-1, 1:-1]
    partial = (core > 0) & (core < 255)
    vertical = np.abs(raw[:, 1:-1, 2:].astype(np.int16) - raw[:, 1:-1, :-2]) == 255
    horizontal = np.abs(raw[:, 2:, 1:-1].astype(np.int16) - raw[:, :-2, 1:-1]) == 255
    plateau_v = vertical & (raw[:, 2:, 1:-1] == core) & (raw[:, :-2, 1:-1] == core)
    plateau_h = horizontal & (raw[:, 1:-1, 2:] == core) & (raw[:, 1:-1, :-2] == core)
    out = []
    for condition in (
        partial,
        partial & (horizontal | vertical),
        partial & (plateau_h | plateau_v),
    ):
        i, y, x = np.nonzero(condition)
        h = np.bincount(i * 4 + core[i, y, x] % 4, minlength=4 * n).reshape(n, 4)
        out.extend((np.log1p(h), h / (h.sum(1, keepdims=True) + 4)))
    return np.column_stack(out)


def features(raw):
    if raw.ndim != 3 or raw.shape[1:] != (SIDE, SIDE) or not len(raw):
        raise ValueError("expected 512x512 ink")
    return np.concatenate(
        [histogram(raw[j : j + CHUNK]) for j in range(0, len(raw), CHUNK)]
    )


def sample(face, gids):
    chunks = []
    for j in range(0, len(gids), CHUNK):
        group = SimpleNamespace(face=face, gids=gids[j : j + CHUNK])
        chunks.append(features(teach(group, SIDE)))
    return np.concatenate(chunks)


def scores(descriptor, x):
    weight = np.array(descriptor["weight"])
    if x.ndim != 2 or x.shape[1:] != weight.shape or not np.isfinite(x).all():
        raise ValueError("incorrect predictor shape")
    return 1 / (1 + np.exp(-np.clip(x @ weight + descriptor["bias"], -60, 60)))


def classify(root, raw):
    meta = read(root / "cff/profile.json")
    if meta["library"] != list(ft.version()) or meta["cutoff"] != CUTOFF:
        raise ValueError("unknown sampling convention")
    return scores(meta, features(raw))


def stats(q, actual):
    return {
        "n": len(q),
        "errors": int(np.count_nonzero((q >= CUTOFF) != actual)),
        "quantiles": np.quantile(q, [0, 0.01, 0.5, 0.99, 1]).tolist(),
    }


def train(root):
    from sklearn.linear_model import LogisticRegression

    sources = [IPAMJ, *FAMILIES["noto"]]
    faces = [ft.Face(str(p), index=0) for p in sources]
    rows, token = rows_for(root, "train")
    cp = [
        r["codepoint"]
        for r in rows
        if all(f.get_char_index(r["codepoint"]) for f in faces)
    ][:COUNT]
    if len(cp) != COUNT:
        raise ValueError("not enough paired training characters")
    obs = np.concatenate([sample(f, [f.get_char_index(u) for u in cp]) for f in faces])
    y = np.repeat([0, 1, 1], COUNT)
    model = LogisticRegression(C=0.35, class_weight="balanced", max_iter=1000).fit(
        obs, y
    )
    meta = {
        "cutoff": CUTOFF,
        "weight": model.coef_[0].tolist(),
        "bias": float(model.intercept_[0]),
        "library": list(ft.version()),
        "source": token,
        "fonts": [digest(p) for p in sources],
        "pairs": COUNT,
        "assessment": {},
    }
    if not np.allclose(model.predict_proba(obs)[:, 1], scores(meta, obs)):
        raise ValueError("inconsistent model export")
    print("training", stats(scores(meta, obs), y), flush=True)
    rows, _ = rows_for(root, "validation")
    for family, paths in FAMILIES.items():
        for style, p in zip(STYLES, paths, strict=True):
            f = ft.Face(str(p), index=0)
            ids = [f.get_char_index(r["codepoint"]) for r in rows]
            q = scores(meta, sample(f, ids))
            key = family + "-" + style
            meta["assessment"][key] = stats(q, family == "noto")
            print(key, meta["assessment"][key], flush=True)
    folder = root / "cff"
    folder.mkdir(exist_ok=True)
    save_json(folder / "profile.json", meta)


def assess(root):
    results = {}
    for part in ("cal_validation", "gj", "ivs", "scale_gj", "view_gj"):
        _, teacher, token = cohort(root, part)
        q = scores(read(root / "cff/profile.json"), sample(teacher.face, teacher.gids))
        results[part] = {
            **stats(q, False),
            "order": token,
            "misses": [teacher.ids[i] for i in np.flatnonzero(q >= CUTOFF)],
        }
        print(part, len(q), len(results[part]["misses"]), q.max(), flush=True)
    save_json(
        root / "cff/probe.json",
        {"model": digest(root / "cff/profile.json"), "results": results},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    a = p.parse_args()
    train(a.root)
    assess(a.root)
