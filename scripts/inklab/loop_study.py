"""Diagnostic with the true topology and coordinates revealed.

These figures describe how much variation is representable, not the
accuracy of inventing missing characters. Family assignments were found
from the training collection and held fixed for this audit.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from loop_templates import Bank
from pieces_data import STYLES
from sources import ROOT
from tree_data import Corpus
from tree_ridge import Vocabulary


def study(group, seed):
    p = group.values.astype(np.float64) / 0.128
    n, m, _ = p.shape
    rng = np.random.default_rng(88932 + seed)
    ix = rng.permutation(n)
    limit = max(2, round(n * 0.2))
    train = p[ix[limit:]]
    check = p[ix[:limit]]
    mean = train.mean(0)
    d = check - mean
    z = (train - mean).reshape(len(train), -1)
    # Isotropic resize plus 2D translation; distinct horizontal/vertical
    # resize plus 2D translation. Both see the true coordinate vector.
    a = np.broadcast_to(np.eye(2)[:, None, :], (2, m, 2))
    b = np.concatenate([a, mean[None]])
    basis = {
        "rigid": a,
        "uniform": b,
        "axes": np.concatenate([a, a * mean]),
        "affine": np.concatenate([a, a * mean, a * mean[:, ::-1]]),
    }
    _, sing, v = np.linalg.svd(z, full_matrices=False)
    residual = {"center": d}
    y = d.reshape(limit, -1)
    for k, q in basis.items():
        x = q.reshape(len(q), -1)
        residual[k] = y - y @ np.linalg.pinv(x) @ x
    for k in (1, 2, 4, 6):
        h = v[:k]
        residual["modes" + str(k)] = y - (y @ h.T) @ h
    err = {
        k: np.sqrt(np.sum(x.reshape(limit, m, 2) ** 2, axis=-1).mean(1))
        for k, x in residual.items()
    }
    axis = np.flatnonzero(group.anchor)
    points = np.stack([p[:, axis].min(1), p[:, axis].max(1)], 1).reshape(n, 4)
    meta = {
        "group": int(group.group),
        "token": int(group.token),
        "n": n,
        "test": limit,
        "points": m,
        "deviation": np.round(np.std(points, axis=0), 3).tolist(),
        "center": np.round(np.median(points, axis=0), 3).tolist(),
        "variance": np.round(np.cumsum(sing**2)[:6] / max(1.0e-10, (sing**2).sum()), 6).tolist(),
        "rms": {k: round(float(v.mean()), 4) for k, v in err.items()},
    }
    return meta, err


def run(root):
    corpus = Corpus(root)
    reg = Vocabulary(corpus.rows["train"])
    result = {}
    for style in STYLES:
        b = Bank(root, style, corpus)
        # Predeclare the minimum frequency and dimensionality so the
        # fixed six-mode reconstruction cannot span the whole space.
        keep = np.flatnonzero(
            (b.templates["table"][:, 3] >= 24) & (b.templates["table"][:, 4] >= 12)
        )
        rows = []
        errors = []
        for g in keep:
            group = b.pattern(g)
            r, x = study(group, g)
            r["key"] = reg.entries[group.token]
            rows.append(r)
            errors.append(x)
        weights = {k: np.concatenate([x[k] for x in errors]) for k in errors[0]}

        def summary(v):
            return [round(float(np.mean(v)), 4), round(float(np.median(v)), 4)]

        metrics = {k: summary(x) for k, x in weights.items()}
        total = sum(v["n"] for v in rows)
        n = sum(v["test"] for v in rows)
        stats = dict(
            families=len(rows),
            total=total,
            withheld=n,
            point_rms=metrics,
            family_rms={k: summary([v["rms"][k] for v in rows]) for k in weights},
            basis_beats_axes=float(np.mean(weights["modes2"] < weights["axes"])),
        )
        result[style] = dict(summary=stats, group=rows)
        print(style, len(rows), total, n, metrics, stats["basis_beats_axes"], flush=True)
        print(
            "wood",
            max([r for r in rows if r["key"] == ("⿰", 0, "木")], key=lambda r: r["n"]),
            flush=True,
        )
    (root / "loop-data" / "study.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    run(**vars(p.parse_args()))
