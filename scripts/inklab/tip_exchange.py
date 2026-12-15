"""Which of two real endings belongs with which of two printed contexts?

No KAGE in training. Alternatives always come from distinct characters
of one typeface, at an identical cut depth and with similar shoulders.
Store pair indices and nuisance variables separately from the model input.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from sources import ROOT, hash_of
from tip_dev import DEV
from tip_set import context
from tip_matrix import Matrix, format_query, encode, BAND
from tip_harvest import STYLE, FAMILIES

FACES = FAMILIES + DEV
HOLD = [s for s, test in zip(FAMILIES, STYLE) if test]
KNOWN = [s for i, (s, test) in enumerate(zip(FAMILIES, STYLE)) if not test and i != 9]
# The first test is deliberately strict. Round only negligible extraction
# noise, not meaningful differences between tapered stems.
TIGHT = np.array([0.0001, 0.00001, 0.00001, 0.00001, 0.00001])
NEAR = np.array([4.0, 0.075, 0.075, 0.075, 0.075])


def inputs(root, scope):
    m = Matrix(root)
    cases = {"train": KNOWN, "dev": DEV, "valid": KNOWN, "held": HOLD}
    split = {"train": 0, "dev": 1, "valid": 1, "held": 2}[scope]
    blocks = []
    for family in cases[scope]:
        j = FACES.index(family)
        src = root / "nibs" / ("dev" if family in DEV else "data") / (family + ".npz")
        h = hash_of(src)
        stamp = json.loads(src.with_suffix(".json").read_text())
        assert stamp["sha256"] == h
        if family in FAMILIES:
            assert h == m.info["sets"][family]["sha256"]
        with np.load(src) as d:
            original = d["row"]
            keep = (original[:, 1] == split) | (original[:, 1] == 4)
            if split == 0:
                keep &= ~np.isin(original[:, 0], m.extra)
            ids = np.flatnonzero(keep)
            tags = original[ids]
            features = d["feat"][ids]
            hidden = d["target"][ids]
            x = np.column_stack(
                [
                    format_query(features, tags[:, 2]),
                    context(d["ink"][ids]).astype(np.float32) / 128 - 0.32,
                ]
            )
            residual = encode(hidden, features)
            code = (residual - m.mean) @ m.basis.T / (m.scale**0.76)
            labels = np.column_stack([np.full(len(ids), j), ids, tags[:, :4]]).astype(np.int32)
            blocks.append([labels, features, x, code, residual.reshape(-1, 97, 2).astype("f")])
    return [np.concatenate(q) for q in zip(*blocks)]


def groups(keys):
    order = np.lexsort(keys.T[::-1])
    sorted_keys = keys[order]
    cuts = np.flatnonzero(np.any(sorted_keys[:-1] != sorted_keys[1:], axis=1)) + 1
    return np.split(order, cuts)


def paired(tag, f, arc, training, seed=45683):
    rng = np.random.default_rng(seed)
    ids = np.flatnonzero(tag[:, 3] != 4)
    out = []
    used = np.zeros(len(tag), bool)
    for group in groups(np.c_[tag[ids, 0], tag[ids, 4], f[ids, 2]]):
        block = ids[group]
        if len(block) < 2:
            continue
        same = f[block, 3:]
        metric = same / NEAR
        order = rng.permutation(len(block))
        # Tiny independent jitter breaks ties among identical shoulders.
        metric = metric + rng.normal(size=metric.shape) * 1e-7
        depth = min(len(block), 36 if training else 96)
        dist, index = cKDTree(metric[order]).query(metric, k=depth, p=np.inf)
        a = block[:, None]
        b = block[order[index]]
        accept = (tag[a, 2] != tag[b, 2]) & (dist <= (2.5 if training else 1.00001))
        i, j = np.nonzero(accept)
        if not len(i):
            continue
        a = block[i]
        b = b[i, j]
        if not training:
            mask = (np.abs(f[a, 3:] - f[b, 3:]) <= NEAR).all(1)
            a = a[mask]
            b = b[mask]
        # A distinguishable pair needs a nontrivial difference after
        # placing both ends at the same two anchors. Order-independent.
        separation = np.zeros(len(a), np.float32)
        for k in range(0, len(a), 12000):
            s = slice(k, k + 12000)
            separation[s] = np.linalg.norm(arc[a[s]] - arc[b[s]], axis=2).mean(1) * BAND
        good = separation >= (1.0 if training else 2.0)
        a = a[good]
        b = b[good]
        separation = separation[good]
        gap = np.abs(f[a, 3:] - f[b, 3:])
        exact = (gap <= TIGHT).all(1)
        if training:
            out.append(np.column_stack([a, b, exact]))
        else:
            # One observation can only participate once. Prefer exact
            # matches first; otherwise use randomized greedy matching.
            rank = np.max(gap / NEAR, axis=1)
            key = (~exact) * 4 + rank * 0.45 + rng.random(len(a))
            for z in np.argsort(key):
                left = a[z]
                right = b[z]
                if used[left] or used[right]:
                    continue
                used[left] = used[right] = True
                out.append([left, right, int(exact[z])])
    result = np.concatenate(out).astype(np.int32) if training else np.array(out, np.int32)
    if not training:
        assert len(np.unique(result[:, :2])) == 2 * len(result)
        rng.shuffle(result)
    i, j = result[:, :2].T
    assert np.all(tag[i, 0] == tag[j, 0]) and np.all(tag[i, 4] == tag[j, 4])
    assert np.all(f[i, 2] == f[j, 2]) and not (tag[i, 2] == tag[j, 2]).any()
    return result


def prepare(root, scope):
    dest = root / "nibs" / "exchange"
    dest.mkdir(exist_ok=True)
    tags, features, x, y, arc = inputs(root, scope)
    pairs = paired(tags, features, arc, scope == "train")
    print(scope, len(x), len(pairs), "all and strict counts", flush=True)
    for mask in (np.ones(len(pairs), bool), pairs[:, 2].astype(bool)):
        print(np.bincount(tags[pairs[mask, 0], 4], minlength=4).tolist(), flush=True)
    output = dest / (scope + ".npz")
    np.savez(output, tags=tags, features=features, x=x, y=y, pairs=pairs)
    print(hash_of(output), flush=True)


def load(root, scope):
    with np.load(root / "nibs" / "exchange" / (scope + ".npz")) as v:
        return dict(v)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--scopes", nargs="+", default=["dev", "valid", "train"])
    o = p.parse_args()
    for scope in o.scopes:
        prepare(o.root, scope)
