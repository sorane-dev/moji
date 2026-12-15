"""Measure transfer of book-specific differences with content matched.

The style observer is trained only on genuine *other* books. A shared
printed/scan artifact across all generated impressions cannot improve a
centered contrast on its own. Report the uncentered distance too. No
statistical test treats the 21 overlapping kanji pairs as independent.
"""

import argparse
from itertools import combinations, permutations
import json
from pathlib import Path
from time import monotonic

import numpy as np

from folio_basis import Brush
from folio_eye import describe, read_eye
from folio_data import load, training_set
from folio_proofs import checked, path
from folio_style import measure
from modes import shrink
from paper_tone import signals
from recognize import make_reader, recognize
from score_kuzu import nearest
from sources import ROOT, hash_of


def mean(x):
    return round(float(np.mean(x, dtype=np.float64)), 7)


def unit(x):
    return x / np.linalg.norm(x, axis=-1, keepdims=True).clip(min=1e-8)


PAIRS = list(combinations(range(7), 2))
PERM = np.asarray(list(permutations(range(7))))


def pairwise(a, b):
    """Each of the 21 rows contains two books and their mean descriptors."""
    a = a.astype(np.float64)
    b = b.astype(np.float64)
    dx = a[:, 0] - a[:, 1]
    dy = b[:, 0] - b[:, 1]
    xx = np.sum(dx**2)
    yy = np.sum(dy**2)
    # A null control can differ by a few grey values at the GPU's
    # rounding threshold, or at float precision inside the observer.
    # Do not normalize near-zero differences into apparent directions.
    small = xx <= 1.0e-6 * max(yy, 1.0e-15)
    xy = (dx * dy).sum(1)
    if small:
        xy[:] = 0.0
    win = np.where(abs(xy) < 1.0e-11, 0.5, xy > 0).astype(np.float64)
    return dict(
        pairs=mean(win),
        winning=win.tolist(),
        contrast=None if small else round(float(xy.sum() / np.sqrt(max(1.0e-18, xx * yy))), 6),
        unresolved=bool(small),
        fraction=round(float(1.0 - ((dx - dy) ** 2).sum() / max(1.0e-18, yy)), 6),
        amplitude=round(float(np.sqrt(xx / max(1.0e-18, yy))), 6),
        cosine=None if small else mean((unit(dx) * unit(dy)).sum(1)),
        distance=mean(np.linalg.norm(a - b, axis=2)),
    )


def school(a, b):
    delta = np.linalg.norm(a[:, None] - b[None], axis=-1)
    aa = a - a.mean(0)
    bb = b - b.mean(0)
    if np.sum(aa**2) <= 1.0e-6 * max(np.sum(bb**2), 1.0e-15):
        aa = np.zeros_like(aa)
    residual = np.linalg.norm(aa[:, None] - bb[None], axis=-1)
    score = aa.astype(np.float64) @ bb.astype(np.float64).T
    permutation_score = score[np.arange(7)[None, :], PERM].sum(1)
    observed = np.trace(score)

    def rate(r):
        rank = np.isclose(r, r.min(1, keepdims=True), rtol=1e-6, atol=1e-8)
        return mean(np.diag(rank) / rank.sum(1))

    return dict(
        uncentered=rate(delta),
        centered=rate(residual),
        permutation=mean(permutation_score >= observed - 1e-8),
        residual=np.round(residual, 5).tolist(),
        distance_matrix=np.round(delta, 5).tolist(),
    )


def blocks(data, keys, language, parity=None):
    index = data["kind"][keys] == language
    if parity is not None:
        index &= (data["rep"][keys] % 2) == parity
    ix = np.flatnonzero(index)
    if not language:
        mat = ix.reshape(7, -1)
        books = data["book"][keys[mat]]
        assert np.all(books == np.arange(7)[:, None])
        assert np.all(data["y"][keys[mat]] == data["y"][keys[mat[:1]]])
    else:
        mat = ix.reshape(21, 2, -1)
        books = data["book"][keys[mat]]
        assert np.all(books == np.asarray(PAIRS)[:, :, None])
        assert np.all(data["y"][keys[mat]] == data["y"][keys[mat[:, :1]]])
    return mat


def compare(a, b, real, ref, kind):
    aa = a[real].astype(np.float64).mean(-2)
    bb = b[ref].astype(np.float64).mean(-2)
    if kind:
        return pairwise(aa, bb)
    pairs = np.array(PAIRS)
    return pairwise(aa[pairs], bb[pairs]) | school(aa, bb)


def cues(eye, ink, fields):
    # The layout comparison gives equal scale to light and dark glyphs.
    # Also report low resolution shape after removing the grey edges.
    low = shrink(ink)
    mask = shrink((ink >= 128).astype(np.uint8) * 255)
    a = fields[:, [0, 1, 3, 4, 7, 8, 9, 13, 14, 18, 19]]
    return dict(
        eye=describe(eye, ink),
        binary=describe(eye, ink, True),
        layout=unit(low.reshape(len(ink), -1)),
        silhouette=unit(mask.reshape(len(ink), -1)),
        manual=a,
    )


def variety(x):
    # Each row corresponds to one book and one character in one matched
    # comparison, repeated with different seeds. No cross-character IoU.
    n, reps = x.shape[:2]
    if reps < 2:
        return None
    flat = x.reshape(n, reps, -1) >= 128
    vals = []
    for i, j in combinations(range(reps), 2):
        a, b = flat[:, i], flat[:, j]
        vals.append(1.0 - (a & b).sum(1) / np.maximum(1, (a | b).sum(1)))
    return mean(vals)


def summarize(x, panel, keys, kind, info, features, reference):
    mat = blocks(panel, keys, kind)
    reps = max(panel["rep"][keys[mat.ravel()]]) + 1
    groups = mat.reshape(-1, reps)
    summary = dict(
        n=mat.size,
        distinct=round(len(np.unique(panel["idx"][keys[mat]]))),
        diversity=variety(x[groups]),
        stats={k: mean(v[mat]) for k, v in info.items()},
    )
    summary["style"] = {k: compare(v, reference[k], mat, mat, kind) for k, v in features.items()}
    return summary


def reader_result(net, ink, y):
    pred, _ = recognize(net, ink)
    rank = (pred > pred[np.arange(len(y)), y - 1, None]).sum(1) + 1
    guessed = pred.argmax(1) + 1
    return guessed, rank


def proximity(x, y, train):
    similarity = np.zeros(len(y), dtype=np.float32)
    row = np.zeros(len(y), dtype=np.int64)
    for c in np.unique(y):
        idx = np.flatnonzero(train["y"][:, 0] == c)
        sel = np.flatnonzero(y == c)
        values, which = nearest(x[sel], train["x"][idx])
        similarity[sel] = values
        row[sel] = train["ids"][idx[which]]
    return similarity, row


def report(root, split, out, device, neighbors):
    proofs, models = checked(root, split, out)
    where = out or path(root, split)
    keys = next(iter(proofs.values()))["keys"]
    assert all(np.array_equal(p["keys"], keys) for p in proofs.values())
    data, meta = load(root, split, True)
    eye = read_eye(root, device)
    reader, rcfg = make_reader(root / "kuzu-reader", device)
    brush = Brush(root, device)
    if rcfg["classes"] != brush.cfg["classes"]:
        raise ValueError("reader labels do not match")
    y = data["y"][keys]
    ref = data["ink"][keys]
    start = monotonic()
    train = training_set(root) if neighbors else None
    summary = dict(
        meta=meta,
        proofs=models,
        keys=keys.tolist(),
        evaluator=hash_of(root / "folio-eye/model.safetensors"),
        reader=hash_of(root / "kuzu-reader/model.safetensors"),
        methods={},
    )
    archive = dict(keys=keys)
    real = None
    for name in ["real", *proofs]:
        proof = proofs.get(name)
        ink = proof["ink"] if proof else ref
        expected = brush.layout.nearest(ink, y)
        guessed, rank = reader_result(reader, ink, y)
        fields = measure(ink)
        signals0 = brush.space.standard(fields, y)
        info = signals(ink) | dict(
            correct=guessed == y,
            top5=rank <= 5,
            density=fields[:, 0],
            slant=fields[:, 9],
            aspect=fields[:, 10],
        )
        if neighbors:
            sim, index = proximity(ink, y, train)
            info.update(similarity=sim, duplicate=sim >= 1.0)
            archive[name + "_neighbor"] = index
        if proof is not None:
            b = data["book"][keys]
            log = brush.layout.log_score(y, archive["real_mode"], proof["weight"][b])
            info.update(
                volume_bits=log,
                kept=proof["modes"] == expected,
                selected_like_real=proof["modes"] == archive["real_mode"],
            )
        else:
            for size in (1, 4, 8, 16):
                chosen = data["order"][:size]
                cue = brush.reference(data["x"][:, chosen], data["sy"][chosen])
                b = data["book"][keys]
                info["gain" + str(size)] = brush.layout.log_score(y, expected, cue.weight[b])
        features = cues(eye, ink, signals0)
        if real is None:
            real = features
        archive[name + "_mode"] = expected
        archive[name + "_guess"] = guessed
        archive[name + "_rank"] = rank
        for code, value in info.items():
            archive[name + "_" + code] = value
        report0 = summary["methods"][name] = {}
        for k, group in enumerate(("kana", "kanji")):
            if not np.any(data["kind"][keys] == k):
                continue
            values = summarize(ink, data, keys, k, info, features, real)
            if name == "real":
                # Real to real control uses disjoint repetitions and therefore
                # only half the drawings on each side.
                left = blocks(data, keys, k, 0)
                right = blocks(data, keys, k, 1)
                values["style"] = {v: compare(t, t, left, right, k) for v, t in real.items()}
            report0[group] = values
            v = values["style"]
            print(
                name,
                group,
                "reader",
                values["stats"]["correct"],
                "variety",
                values["diversity"],
                {
                    t: (v[t]["pairs"], v[t]["contrast"], v[t]["fraction"])
                    for t in ["eye", "binary", "layout"]
                },
                round(monotonic() - start, 2),
                flush=True,
            )
    np.savez_compressed(where / "measurements.npz", **archive)
    (where / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["test", "val"], default="val")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--out", type=Path)
    p.add_argument("--neighbors", action="store_true")
    report(**vars(p.parse_args()))
