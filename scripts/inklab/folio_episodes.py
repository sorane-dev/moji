"""Build private training episodes with presentation changes.

A style panel and its supervised target crops share a training book and
the same synthetic perturbation, but no page or label. Augmentation
makes exact assignment to one of the 29 training books insufficient.
"""

import argparse
from pathlib import Path
import json
from time import monotonic
import numpy as np
import torch
from torch.nn import functional as F

from archive import PAGE
from folio_data import folder, read, training_set
from folio_style import Space, measure
from sources import ROOT, hash_of


def presentation(count, rng):
    # Optical slant (dx/dy), x/y scale, ink gain in pixels, edge blur,
    # contrast exponent, ratio of lateral to vertical ink spread.
    v = rng.uniform(-1, 1, size=(count, 7))
    v[:, 0] *= 0.18
    v[:, 1:3] = 0.99 + 0.094 * v[:, 1:3]
    v[:, 3] *= 0.62
    v[:, 4] = np.maximum(0.0, v[:, 4]) * 0.78
    v[:, 5] = np.exp(0.36 * v[:, 5])
    v[:, 6] = 0.5 + 0.46 * v[:, 6]
    return v.astype(np.float32)


def change(x, p):
    # Implement the very same transformation for the precomputed support
    # crops on CPU and the moving target on the training device.
    n = len(x)
    u = torch.linspace(-1.0, 1.0, 64, device=x.device)
    px = u.view(1, 1, -1)
    py = u.view(1, -1, 1)
    slope, sx, sy, width, blur, gamma, balance = p[:, :, None, None].unbind(1)
    y = py / sy
    v = (px - y * slope) / sx
    grid = torch.stack([v, y.expand(-1, -1, 64)], -1)
    r = F.grid_sample(
        x.float().view(n, 1, 64, 64) / 255.0, grid, mode="bilinear", align_corners=True
    )[:, 0]
    z = (r - 0.5) * width.sign()
    # Edge replication avoids copying ink to the opposite margin.
    neighbor_peak_x = torch.maximum(
        torch.cat([z[:, :, 1:], z[:, :, -1:]], 2), torch.cat([z[:, :, :1], z[:, :, :-1]], 2)
    )
    h = torch.maximum(torch.cat([z[:, 1:], z[:, -1:]], 1), torch.cat([z[:, :1], z[:, :-1]], 1))
    spread = balance * (neighbor_peak_x - z).clamp_min(0) + (1.0 - balance) * (h - z).clamp_min(0)
    value = (r + width * spread).clamp(0, 1)
    smooth = F.avg_pool2d(value[:, None], 3, 1, 1)[:, 0]
    value = value + blur * (smooth - value)
    return value.clamp(0.0, 1.0).pow(gamma)


def draw(rng, idx, y, count, exponent):
    pos = y[idx]
    mass = np.bincount(pos)[pos].astype(np.float64) ** (-exponent)
    return rng.choice(idx, size=count, p=mass / mass.sum())


def support_pool(rng, idx, y, n):
    # Weighted sampling of 16 different transcriptions without replacement.
    order = np.argsort(y[idx], kind="stable")
    opt, num = np.unique(y[idx], return_counts=True)
    left = num.cumsum() - num
    assert len(opt) >= 16
    prob = np.log(num.astype(float)) * 0.46
    random = rng.gumbel(size=(n, len(prob))) + prob
    char = np.argpartition(-random, 15, axis=1)[:, :16]
    char = np.take_along_axis(char, rng.random(char.shape).argsort(1), axis=1)
    take = left[char] + (rng.random(char.shape) * num[char]).astype(int)
    return idx[order[take]]


def episodes(data, per_book, seed):
    rng = np.random.default_rng(seed)
    supports = []
    queries = []
    books = []
    y = data["y"][:, 0]
    page = data["rows"][:, PAGE]
    for book in np.unique(data["b"]):
        idx = np.flatnonzero(data["b"] == book)
        pages = np.unique(page[idx])
        for chunk in np.array_split(np.arange(per_book), min(per_book, 16)):
            n = len(chunk)
            choice = rng.permutation(pages)[: max(5, len(pages) // 4)]
            seen = np.isin(page[idx], choice)
            group = support_pool(rng, idx[seen], y, n)
            avail = idx[~seen]
            raw = draw(rng, avail, y, (n, 256), 0.53)
            kept = ~(y[raw][:, :, None] == y[group][:, None, :]).any(-1)
            if not (kept.sum(1) >= 64).all():
                raise ValueError("not enough targets")
            trial = np.take_along_axis(
                raw, (-kept.astype("int8")).argsort(axis=1, kind="stable")[:, :64], axis=1
            )
            assert not np.any(
                (page[trial][:, :, None] == page[group][:, None, :])
                | (y[trial][:, :, None] == y[group][:, None, :])
            )
            supports.append(group)
            queries.append(trial)
            books.extend([int(book)] * n)
    sheet = np.concatenate(supports)
    goals = np.concatenate(queries)
    style = presentation(len(goals), rng)
    return dict(sheet=sheet, goals=goals, book=np.array(books), style=style)


def tokens(space, f, y):
    return np.concatenate([space.standard(f, y), space.encode(f, y)], axis=-1).astype("float32")


def run(a):
    t = monotonic()
    base = folder(a.root)
    data = training_set(a.root)
    space = Space(a.root)
    manifest = read(base / "features.json")
    assert manifest["key"] == data["key"] and manifest["sha"] == hash_of(base / "features.npy")
    feature = np.load(base / "features.npy", mmap_mode="r")
    panel = episodes(data, a.per_book, a.seed)
    sy = data["y"][panel["sheet"], 0]
    basecode = tokens(space, feature[panel["sheet"]], sy)
    matrix = np.empty_like(basecode)
    for i in range(0, len(matrix), 32):
        part = slice(i, i + 32)
        idx = panel["sheet"][part].ravel()
        x = torch.from_numpy(data["x"][idx])
        params = torch.from_numpy(np.repeat(panel["style"][part], 16, axis=0))
        converted = (change(x, params) * 255.0).round().byte().numpy()
        phi = measure(converted).reshape(len(idx) // 16, 16, -1)
        matrix[part] = tokens(space, phi, sy[part])
        if i % 2048 == 0:
            print(i, len(matrix), round(monotonic() - t, 2), flush=True)
    assert np.isfinite(matrix).all()
    file = a.out or base / "episodes.npz"
    np.savez(file, **panel, plain=basecode.astype("float16"), aug=matrix.astype("float16"))
    stamp = dict(
        seed=a.seed,
        per_book=a.per_book,
        train=data["key"],
        sha=hash_of(file),
        palette=hash_of(base / "palette.npz"),
        n=len(matrix),
        cues=matrix.shape[-1],
        distinct=len(np.unique(panel["goals"])),
        targets=panel["goals"].size,
    )
    file.with_suffix(".json").write_text(json.dumps(stamp, indent=1) + "\n")
    print(stamp, round(monotonic() - t, 2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--per-book", type=int, default=1024)
    p.add_argument("--out", type=Path)
    p.add_argument("--seed", type=int, default=651225)
    run(p.parse_args())
