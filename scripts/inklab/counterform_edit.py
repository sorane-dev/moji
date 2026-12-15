"""Revise the movable points of a pair without changing its CFF program."""

from functools import lru_cache

import numpy as np
from scipy.linalg import solve
import torch

from counterform import restore
from counterform_features import observe
from elastic_axes import imprint
from elastic_curves import polygon
from pieces_data import STYLES
from sources import hash_of

# Selected on the validation set for an image-guided first draft.
SELECTED = "soft"

METHODS = {
    "point": (1.0, 0.0, 0.0),
    "soft": (0.55, 0.45, 0.0),
    "strong": (1.23, 0.45, 0.0),
    "contour": (1.0, 0.45, 0.0),
    "stem": (1.0, 1.45, 0.0),
    "sure": (1.0, 0.45, 0.7),
}


def valid(ports, formula):
    return (
        len(ports) == 2
        and formula[0] in ("⿰", "⿱")
        and not any(p.get("traced") for p in ports)
        and all(
            m.get("operator") == formula[0] and m.get("location") == [s]
            for s, m in enumerate(ports)
        )
    )


def flatten(layers, tags, f, guide, style):
    # A live draft may include float32 and float64 CFFs. Compute the
    # same quantized plane as a restored layer cache (JSON numbers).
    layers = [[(cmd, np.asarray(pts, dtype=float)) for cmd, pts in p] for p in layers]
    x, marks, ends, _, _, take = polygon(layers[0] + layers[1])
    split = ends[len(layers[0]) - 1] + 1
    counts = [max(1, c["count"]) for c in tags]
    fields = [imprint(x) for x in layers]
    observe_row = observe(
        x,
        marks == 1,
        np.isin(np.arange(len(x)), ends),
        split,
        counts,
        f[0] == "⿱",
        STYLES.index(style),
        fields,
        guide,
    )
    return x, take, observe_row


def pools(d, batch=24):
    indices = sorted(d, key=lambda i: len(d[i][0]))
    for j in range(0, len(indices), batch):
        yield indices[j : j + batch]


@torch.inference_mode()
def predict(net, d):
    for ids in pools(d):
        cap = max(len(d[i][0]) for i in ids)

        def build(what, dtype):
            out = np.zeros((len(ids), cap, d[ids[0]][2][what].shape[-1]), dtype)
            for j, i in enumerate(ids):
                v = d[i][2][what]
                out[j, : len(v)] = v
            return torch.from_numpy(out)

        mask = torch.arange(cap)[None, :] < torch.tensor([len(d[i][0]) for i in ids])[:, None]
        z = build(1, np.float32 if net.scale == 4.0 else np.float16).float()
        move, log = net(z, build(0, np.uint8), build(2, np.int64), mask)
        for j, i in enumerate(ids):
            n = len(d[i][0])
            yield i, move[j, :n].numpy().astype(float), log[j, :n].numpy().astype(float)


@lru_cache(maxsize=3)
def network(path, stamp):
    return restore(path, "cpu")[0]


def stiffen(x, link, step, strength):
    # Narrow strokes and short tangents should move together. Add quadratic
    # penalties on neighbouring differences, then solve one sparse graph
    # Laplacian plus a diagonal separately for each coordinate.
    j = link[:, 1]
    i = np.arange(len(x))
    length = np.linalg.norm(x - x[j], axis=-1)
    costs = strength * 2.3 / (1.0 + (length / 5.0) ** 2)
    result = np.empty_like(step)
    for axis in (0, 1):
        equal = x[:, axis] == x[j, axis]
        value = costs + equal * 1.0e4
        h = np.eye(len(i))
        np.add.at(h, (i, i), value)
        np.add.at(h, (j, j), value)
        np.add.at(h, (i, j), -value)
        np.add.at(h, (j, i), -value)
        result[:, axis] = solve(h, step[:, axis], assume_a="pos", check_finite=False)
        # Set truly shared coordinates exactly before rounding in the OTF.
        if equal.any():
            comp = i.copy()
            for a, b in zip(i[equal], j[equal]):
                comp[comp == comp[b]] = comp[a]
            counts = np.bincount(comp, minlength=len(i)).clip(1)
            result[:, axis] = (
                np.bincount(comp, weights=result[:, axis], minlength=len(i)) / counts
            )[comp]
    return result


def adjust(layers, origin, motion, log, name, project=None):
    scale, stiff, avoid = METHODS[name]
    x, where, (_, _, link) = origin
    motion = motion.clip(-6, 6)
    if avoid:
        motion *= 1.0 - avoid / (1.0 + np.exp(-2.1 * (log - 0.25)))
    step = motion if not stiff else stiffen(x, link, motion, stiff)
    if project is not None:
        step = project(layers, origin, step)
    coords = x + step * scale
    shapes = layers[0] + layers[1]
    paths = [(cmd, coords[g]) for (cmd, _), g in zip(shapes, where, strict=True)]
    note = dict(
        mean=float(abs(step * scale).mean()),
        maximum=float(abs(step * scale).max()),
        uncertainty=float(np.exp(log).mean()),
    )
    return [paths[: len(layers[0])], paths[len(layers[0]) :]], note


def propose(root, style, rows, guides, methods, model=None):
    base = model or root / "counterform"
    stamp = hash_of(base / "model.safetensors")
    net = network(base, stamp)
    available = {
        i: flatten(layers, ports, f, guides[i], style)
        for i, (layers, ports, f, ok) in enumerate(rows)
        if ok
    }
    drafts = {k: {} for k in methods}
    for i, motion, log in predict(net, available):
        for k in methods:
            drafts[k][i] = adjust(rows[i][0], available[i], motion, log, k)
    return drafts, dict(
        model=stamp, config=hash_of(base / "config.json"), settings={k: METHODS[k] for k in methods}
    )


def revise(root, style, rows, guides, method):
    changes, _ = propose(root, style, rows, guides, [method])
    results = []
    for i, (layers, info, _, active) in enumerate(rows):
        if active:
            layers, note = changes[method][i]
            info = [p | dict(revision=method, shift=note) for p in info]
        results.append((layers, info))
    return results
