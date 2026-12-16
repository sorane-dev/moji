"""Stronger controls for region extraction and template matching.

All methods use the same child labels, KAGE library and 48 px crops.
The oracle-axis row below may use the ground truth axis, never child IDs.
"""

from argparse import ArgumentParser

import numpy as np
import torch
from cool import pace
from torch.nn import functional as F

from . import HOME
from .divide import both, bounds, evidence, split_boxes, straight
from .lookup import Library, soft, unique_labels
from .partition import infer, restore


def path(pic, axis):
    # Dynamic programming over paths with horizontal steps in {-1, 0, +1}.
    mat = pic.T if axis else pic
    h, w = mat.shape
    x, _, sw, _ = bounds(mat)
    pos = (np.arange(w) - x) / max(1, sw)
    penalty = 0.048 * np.abs(pos - 0.5)
    penalty[(pos < 0.165) | (pos > 0.835)] = np.inf
    pen = mat.astype(float) / 255
    cost = (
        pen * 0.5 + 0.25 * (np.roll(pen, 1, axis=1) + np.roll(pen, -1, axis=1))
    ) + penalty
    slopes = np.zeros((h, w), np.int8)
    prev = cost[0]
    choices = np.empty((3, w))
    for i in range(1, h):
        choices[0] = prev
        choices[1, 1:] = prev[:-1] + 0.036
        choices[2, :-1] = prev[1:] + 0.036
        choices[1, 0] = choices[2, -1] = np.inf
        k = choices.argmin(axis=0)
        slopes[i] = (k == 2).astype(np.int8) - (k == 1)
        prev = cost[i] + choices.min(axis=0)
    cut = np.empty(h, np.int32)
    cut[-1] = v = np.argmin(prev)
    score = prev[v] / h
    for i in range(h - 1, 0, -1):
        v += slopes[i, v]
        cut[i - 1] = v
    mask = np.arange(w)[None, :] < cut[:, None]
    return score, (mask.T if axis else mask).astype(np.float32)


def detect(image, method):
    options = []
    for a in (0, 1):
        if method == "line":
            cost, x = straight(image, a)
            mask = (np.indices(image.shape)[1 - a] < x).astype(np.float32)
        else:
            cost, mask = path(image, a)
        options.append((cost, mask))
    return options


def control(pic, opt, axis):
    box, views = split_boxes(pic, opt[axis][1])
    if (box[:, 2:] < 4).any():
        x = opt[axis][1] >= 0.5
        from .divide import pack_crops

        _, views = pack_crops(pic * x, pic * (~x))
    return views


def gradients(x):
    # Eight oriented gradient bins in each 6x6 cell, with clipping and
    # local contrast normalization, plus the same low-pass control.
    f = x[:, None].float() / 255
    kern = torch.tensor(
        [[1, 2, 1], [0, 0, 0], [-1, -2, -1]], device=x.device, dtype=f.dtype
    )
    xy = F.conv2d(f, torch.stack((kern, kern.T))[:, None], padding=1)
    angles = torch.arange(8, device=x.device, dtype=f.dtype) * np.pi / 4
    dirs = torch.stack([angles.cos(), angles.sin()], dim=1)
    hist = F.conv2d(xy, dirs[:, :, None, None]).relu()
    hist = F.avg_pool2d(hist, 6)
    hist = F.normalize(F.normalize(hist, dim=1).clamp(max=0.41), dim=1)
    return F.normalize(hist.flatten(1), dim=1)


@torch.no_grad()
def nearest(lib, queries, batch=64, limit=48):
    ids = []
    scores = []
    for i in range(0, len(queries), batch):
        q = torch.as_tensor(queries[i : i + batch], device=lib.device)
        affinity = 0.6 * (gradients(q) @ lib.histogram.T) + 0.4 * (
            soft(q) @ lib.cosine.T
        )
        values, index = affinity.topk(limit, dim=1)
        scores.append(values.cpu().numpy())
        ids.append(index.cpu().numpy())
        pace(lib.device)
    return np.vstack(ids), np.vstack(scores)


def compare(lib, queries, batch=64):
    ids, _ = nearest(lib, queries, batch)
    return unique_labels(ids, lib, 5).reshape(-1, 2, 5)


def run(a):
    lib = Library(a.device)
    lib.histogram = lib.dense(gradients)
    split = restore(HOME / "split", a.device)
    for group in a.set:
        out = HOME / "controls" / group
        out.mkdir(exist_ok=True, parents=True)
        for name in a.fonts:
            row = np.load(HOME / "benchmark" / group / (name + ".npz"))
            truth = row["truth"]
            with np.load(HOME / "teachers" / (name + ".npz")) as font:
                mapping = {ord(c): i for i, c in enumerate(font["c"])}
                imgs = font["ink"][[mapping[c] for c in truth[:, 1]]]
            decision, weights = infer(split, np.stack([evidence(v) for v in imgs]))
            assert np.array_equal(row["net"], decision.argmax(1))
            results = {"truth": truth}
            hands = {"net": row["net"], "given": row["given"]}
            candidates = np.array(
                [
                    [v for _, v in both(pic, p)]
                    for pic, p in zip(imgs, weights, strict=True)
                ]
            )
            crops = {
                k: candidates[np.arange(len(imgs)), axis] for k, axis in hands.items()
            }
            for method in ("line", "seam"):
                opts = [detect(pic, method) for pic in imgs]
                axes = np.argmin([[t for t, m in opt] for opt in opts], axis=1)
                hands[method] = axes
                if method == "line":
                    assert np.array_equal(row["rule"], axes)
                for label in (method, method + "given"):
                    if label.endswith("given"):
                        hands[label] = row["given"]
                    crops[label] = np.array(
                        [
                            control(p, o, x)
                            for p, o, x in zip(imgs, opts, hands[label], strict=True)
                        ]
                    )
            for label, images in crops.items():
                query = images.reshape(-1, 48, 48)
                results[label] = hands[label]
                if label in ("net", "given"):
                    for m in ("soft", "blend", "learned"):
                        k = label + "_" + m
                        results[k] = row[k]
                else:
                    for m, (ix, v) in lib.ranks(
                        query, methods=("soft", "blend", "learned")
                    ).items():
                        results[label + "_" + m] = unique_labels(ix, lib, 5).reshape(
                            -1, 2, 5
                        )
                if lib.cosine is None:
                    lib.cosine = lib.dense(soft)
                results[label + "_hist"] = compare(lib, query)
                ok = results[label] == truth[:, 2]
                scores = [
                    int(
                        (
                            ok
                            & (results[label + "_" + m][:, :, 0] == truth[:, 4:]).all(1)
                        ).sum()
                    )
                    for m in ("soft", "hist", "learned", "blend")
                ]
                print(group, name, label, len(ok), int(ok.sum()), *scores, flush=True)
            np.savez_compressed(out / (name + ".npz"), **results)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--device", default="cuda")
    p.add_argument(
        "--set",
        nargs="+",
        choices=("val", "test", "extra"),
        default=["val", "test", "extra"],
    )
    p.add_argument("--fonts", nargs="+", default=["noto", "biz", "sans", "shippori"])
    run(p.parse_args())
