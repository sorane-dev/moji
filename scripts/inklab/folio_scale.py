"""How much evidence is needed to distinguish two held-out volumes?

For each contrast, select one drawing per label and the *same* labels
from both volumes. For each label the two generated images share noise.
For the real-to-real upper control, the two impressions of a book must
be distinct. The Monte Carlo repetitions are not independent books.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from folio_data import load
from folio_eye import describe, read_eye
from folio_proofs import checked, path
from score_folio import PAIRS, blocks
from sources import ROOT, hash_of


def picks(n, repeat, trials, seed):
    # Share trials between methods and books. Stratify single-letter
    # inspection by label to evaluate sparse and frequent letters equally.
    rng = np.random.default_rng(seed)
    grid = rng.random((trials, n)).argsort(1)
    w = rng.integers(repeat, size=(trials, n))
    other = (w + 1 + rng.integers(repeat - 1, size=(trials, n))) % repeat
    return grid, w, other


def sizes(distance, real, rng, unresolved):
    n = distance.shape[0]
    order, i, j = rng
    dx = distance[order, i].cumsum(1, dtype=np.float64)
    dy = real[order, j].cumsum(1, dtype=np.float64)
    ans = {}
    for amount in [1, 2, 4, 8, 16, 20]:
        if amount > n:
            continue
        if amount == 1:
            z = np.einsum("ird,isd->irs", distance, real)
            # Restrict both controls and generated examples to exactly
            # the same set of repetitions.
            z = z[:, ~np.eye(distance.shape[1], dtype=bool)]
        else:
            z = (dx[:, amount - 1] * dy[:, amount - 1]).sum(1)
        win = np.where(abs(z) < 1.0e-9, 0.5, z > 0)
        ans[amount] = 0.5 if unresolved else float(win.mean())
    return ans


def charts(k, data, keys, features):
    ix = blocks(data, keys, k)
    if k == 0:
        ix = ix[np.asarray(PAIRS)]
    repeat = [8, 4][k]
    between = features[ix].astype(np.float64)
    dif = between[:, 0] - between[:, 1]
    return dif.reshape(len(PAIRS), -1, repeat, dif.shape[-1])


def scale(real, guess, trials, seed):
    values = []
    contrast = np.sum(guess.mean((1, 2)) ** 2) / max(np.sum(real.mean((1, 2)) ** 2), 1.0e-18)
    for pair, (x, y) in enumerate(zip(guess, real, strict=True)):
        rng = picks(*x.shape[:2], trials, seed + pair * 113)
        values.append(sizes(x, y, rng, contrast <= 0.000001))
    summary = {}
    for key in values[0]:
        v = np.array([t[key] for t in values])
        leave = [
            float(np.mean([z for z, p in zip(v, PAIRS, strict=True) if j not in p]))
            for j in range(7)
        ]
        summary[key] = dict(
            mean=float(v.mean()), leaving_one_out=leave, per_pair=v.round(7).tolist()
        )
    return summary


def assess(root, split, trials, seed):
    t = monotonic()
    proofs, models = checked(root, split)
    data, meta = load(root, split, True)
    keys = np.arange(meta["queries"])
    assert all(np.array_equal(g["keys"], keys) for g in proofs.values())
    eye = read_eye(root)
    result = dict(
        seed=seed,
        trials=trials,
        proofs=hash_of(path(root, split) / "ready.json"),
        split=split,
        eye=hash_of(root / "folio-eye/model.safetensors"),
        methods={},
    )
    for binary, label in enumerate(["gray", "binary"]):
        target = describe(eye, data["ink"], bool(binary))
        actual = [charts(k, data, keys, target) for k in (0, 1)]
        results = result["methods"][label] = {}
        for name in ["real", *proofs]:
            desc = target if name == "real" else describe(eye, proofs[name]["ink"], bool(binary))
            levels = results[name] = {}
            for k, kind in enumerate(("kana", "kanji")):
                view = charts(k, data, keys, desc)
                levels[kind] = scale(actual[k], view, trials, seed)
            print(
                label,
                name,
                [[round(r["mean"], 3) for r in level.values()] for level in levels.values()],
                round(monotonic() - t, 1),
                flush=True,
            )
    (path(root, split) / "scale.json").write_text(
        json.dumps(result, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test"], default="test")
    p.add_argument("--trials", type=int, default=1024)
    p.add_argument("--seed", type=int, default=511180)
    assess(**vars(p.parse_args()))
