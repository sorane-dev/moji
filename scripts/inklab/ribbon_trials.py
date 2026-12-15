"""Occlusion stress test with isolated, previously unseen pieces of type.

Both original layers are available only for scoring. In 'hint' mode the
network and both baselines share a chord through the unobstructed layer.
In 'search' mode they receive only the overprint and the writing axis.
"""

from argparse import ArgumentParser
from pathlib import Path

import cv2
import numpy as np

from kana_data import SEQUENCE, names, positions, read
from panel_context import write
from ribbon_eye import Align, FOLDER, Guide, network, segment
from ribbon_shape import X
from sources import ROOT, hash_of


def pieces(plate, letters=SEQUENCE):
    for c, img in zip(SEQUENCE, plate, strict=True):
        if c not in letters:
            continue
        _, labels, stats, _ = cv2.connectedComponentsWithStats((img > 45).astype("uint8"))
        for j, (x, y, w, h, m) in enumerate(stats[1:], 1):
            a = labels == j
            axis = int(h > w)
            if axis:
                a = a.T
                w, h = h, w
                y, x = x, y
            if w < 32 or w < h * 1.82 or m < 70 or a.sum(0).max() > w * 0.5:
                continue
            rows = a[:, x : x + w]
            starts = np.count_nonzero(np.diff(np.r_[np.zeros((1, w)), rows], axis=0) > 0, 0)
            if (starts > 1).mean() > 0.04:
                continue
            near = cv2.dilate(a.astype(np.uint8), np.ones((3, 3), np.uint8))
            g = near * (img.T if axis else img)
            center = np.array([x + w // 2, y + h // 2])
            ink = cv2.warpAffine(g, np.column_stack([np.eye(2), 64 - center]), (128, 128))
            yield c, axis, int(w), ink.astype(np.float32) / 255


def testcases(plate, rng, repeats=4):
    strokes = list(pieces(plate))
    for c, axis, w, a in strokes:
        mass = a.sum(0)
        y = (X @ a) / mass.clip(0.1)
        left, right = np.where(mass > 0.5)[0][[0, -1]]

        def center(i):
            return np.median(y[i : i + 5])

        hint = Align.make([[left, center(left)], [right + 1, center(right - 4)]])
        for rep in range(repeats):
            b = np.zeros_like(a)
            n = 1 + rep % 2
            for q in range(n):
                _, _, _, item = strokes[rng.integers(len(strokes))]
                x = int(64 + w * ((q + rng.uniform(0.08, 0.92)) / n - 0.5))
                shift = int(np.rint(y[x] - 64 + rng.uniform(-3, 3))) if mass[x] > 0.5 else 0
                cross = cv2.warpAffine(
                    item.T, np.float32([[1, 0, x - 64], [0, 1, shift]]), (128, 128)
                )
                b += cross * (1 - b)
            if np.count_nonzero((b >= 0.5) & (a >= 0.5)) < 6:
                continue
            yield c, axis, a, b, hint, n


def linear(ink):
    # Truncate abnormally long runs. Infer missing widths and centres from
    # the nearest evidence on each side of a crossing. Coordinates x,y.
    u = np.arange(len(ink))
    v = np.arange(ink.shape[1]) + 0.5
    y = ink > 0.40
    ix = np.argmin(np.where(y, abs(v - 24.0), 40.0), axis=1)
    start = np.where(y, 0, v)
    end = np.where(y, 48, v)
    lo = np.maximum.accumulate(start, axis=1)[u, ix]
    hi = np.minimum.accumulate(end[:, ::-1], axis=1)[:, ::-1][u, ix]
    near = (lo[:, None] <= v) & (v <= hi[:, None])
    z = ink * near
    m = z.sum(1)
    center = (z @ v) / m.clip(0.01)
    good = (m > 0.5) & (abs(center - 24) < 13) & (u >= 11) & (u <= 85)
    if not np.any(good):
        return np.zeros_like(ink)
    width = np.quantile(m[good], 0.45)
    keep = good & (m < width * 1.7 + 2.3) & (abs(center - 24) < 9)
    if not np.any(keep):
        return np.zeros_like(ink)

    def fill(t):
        return np.interp(u, u[keep], t[keep])

    gap = abs(fill(center)[:, None] - v)
    pr = np.clip(0.5 + 0.5 * fill(m)[:, None] - gap, 0, 1)
    return np.where(keep[:, None], z, pr * ((u >= 14) & (u < 82))[:, None]).astype(np.float32)


def score(pr, a, b):
    x = pr >= 0.5
    t = a >= 0.5
    occ = b >= 0.5

    def jac(region):
        return np.sum(x & t & region) / max(1, np.sum((x | t) & region))

    def center(z):
        return (X @ z) / z.sum(0).clip(0.1)

    both = (a.sum(0) > 1) & (pr.sum(0) > 1)
    return [
        jac(True),
        jac(~occ),
        jac(occ),
        np.sum(x & t & occ) / max(1, np.sum(t & occ)),
        np.sum(x & ~t & occ) / max(1, np.sum(occ & ~t)),
        np.sum(both) / max(1, np.sum(a.sum(0) > 1)),
        np.sum(abs(center(pr) - center(a)) * both) / max(1, np.sum(both)),
        np.sum(abs(pr.sum(0) - a.sum(0)) * both) / max(1, np.sum(both)),
    ]


def predict(guide, net, cases, mode):
    fits = []
    batch = []
    for c, _, a, b, hint, _ in cases:
        image = a + (1 - a) * b
        if mode == "hint":
            fit = hint
        else:
            best = guide(image, 1, 1)
            fit = best[0].align() if best else None
        fits.append(fit)
        batch.append(fit.crop(image) if fit is not None else np.zeros((96, 48), np.float32))
    estimates = segment(net, batch)[0]
    for fit, crop, z, (_, _, a, b, _, _) in zip(fits, batch, estimates, cases, strict=True):
        if fit is None:
            yield [score(np.zeros_like(a), a, b)] * 3
        else:
            yield [score(fit.warp(p), a, b) for p in (crop, linear(crop), z)]


def trial(root, model, seed):
    import torch

    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    im = read(root)
    folder = root / FOLDER
    net = network(root, model)
    guide = Guide(root)
    labels = "IoU public hidden recall spill support center width".split()
    methods = "input interpolate learned".split()
    scopes = {}
    for split in ("val", "test", "final", "extra"):
        sub = {}
        for i in positions(split):
            cases = list(testcases(im[i], np.random.default_rng(seed + i)))
            assert cases
            scores = {}
            for mode in ("hint", "search"):
                values = np.array(list(predict(guide, net, cases, mode)))
                scores[mode] = values.mean(0)
            sub[names()[i]] = dict(
                n=len(cases),
                vertical=sum(z[1] for z in cases),
                hint=scores["hint"].tolist(),
                search=scores["search"].tolist(),
            )
        summary = {}
        for mode in ("hint", "search"):
            mean = np.mean([t[mode] for t in sub.values()], 0)
            summary[mode] = {
                k: dict(zip(labels, row, strict=True)) for k, row in zip(methods, mean, strict=True)
            }
            print(split, sum(t["n"] for t in sub.values()), mode, mean.round(3), flush=True)
        scopes[split] = dict(faces=sub, mean=summary)
    write(
        folder / (model + "-trials.json"),
        dict(
            model=model,
            seed=seed,
            sha=hash_of(folder / (model + ".npz")),
            data=hash_of(root / "kana/ink.npy"),
            methods=methods,
            labels=labels,
            scores=scopes,
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", default="compact")
    p.add_argument("--seed", type=int, default=841211)
    trial(**vars(p.parse_args()))
