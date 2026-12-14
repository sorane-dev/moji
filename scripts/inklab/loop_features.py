"""Learn how a companion influences shape and occupied space.

For each role, compute optical descriptors from the inferred outlines.
A training row's features about the other roles exclude that row. The
model therefore needs no component sample of the composition it will draw.
"""

import argparse
from pathlib import Path
from time import monotonic
import json

import numpy as np

from loop_templates import Bank
from tree_data import Corpus
from elastic_curves import render
from sources import ROOT, hash_of
from pieces_data import STYLES

N = 64
TILES = 8
GROUPS = 3


def prints_of(data, ids, n=N):
    choose = [slice(data.loop[j], data.loop[j + 1]) for j in ids]
    coord = np.vstack([data.coords[s] for s in choose]).astype(np.float64)
    anchor = np.concatenate([data.anchor[s] for s in choose])
    ends = np.cumsum([s.stop - s.start for s in choose]) - 1
    return render(coord * 0.128, np.where(anchor, 1, 2).astype(np.uint8), ends.astype(np.int16), n)


def optical(parts, z):
    b = parts.bounds / 1000.0
    # Outer margins, ink weight, white between strokes and the
    # dependence of these quantities on direction.
    crop = b[:, :, 2:] - b[:, :, :2]
    occupy = (parts.ink * 0.000001).clip(0)
    compact = occupy / np.prod(crop, 2).clip(0.01)
    data = [
        b,
        crop,
        occupy[:, :, None],
        compact[:, :, None],
        np.log1p(parts.points)[:, :, None],
        np.log1p(parts.loops)[:, :, None],
        np.log1p(parts.anchors)[:, :, None],
    ]
    coeff = []
    for start in range(0, len(z), 128):
        t = z[start : start + 128].astype(np.float32) / 255.0
        n = len(t)
        tabs = [
            t.reshape(n, GROUPS, TILES, N // TILES, TILES, N // TILES)
            .mean((3, 5))
            .reshape(n, GROUPS, -1)
        ]
        for s in [t, t.swapaxes(-1, -2)]:
            d = np.abs(np.diff(s, axis=3, prepend=0.0, append=0.0)).sum(3) * 0.5
            coarse = s.reshape(n, GROUPS, TILES, N // TILES, N).max(3)
            left = np.argmax(coarse > 0.38, 3) / N
            right = 1.0 - np.argmax(coarse[:, :, :, ::-1] > 0.38, 3) / N
            walls = np.max(coarse, 3) > 0.38
            tabs.extend(
                [
                    d.reshape(n, GROUPS, TILES, N // TILES).mean(3),
                    np.where(walls, left, 0.5),
                    np.where(walls, right, 0.5),
                ]
            )
        coeff.append(np.concatenate(tabs, 2).astype("float32"))
    return np.concatenate([*data, np.concatenate(coeff)], 2).astype("float32")


def context(parts, p):
    links = parts.links
    used = links > 0
    good = used & (parts.ink > 0)
    count = parts.occurs
    # Downweight assignments with missing pieces and low recurrence.
    complete = (~used | good).all(1)
    trust = good * (0.11 + 0.89 * parts.confidence) * (0.21 + 0.79 * complete[:, None])
    population = np.sqrt(parts.examples / np.maximum(1, count))
    trust = trust * (0.25 + 0.75 * population)
    width = p.shape[-1]
    n = links.max() + 1
    mean = np.zeros((n, width), np.float64)
    size = np.zeros((n, 1), np.float64)
    for s in range(GROUPS):
        np.add.at(mean, links[:, s], p[:, s] * trust[:, s, None])
        np.add.at(size, links[:, s], trust[:, s, None])
    # Compute precise leave-one-out totals before the float32 cast.
    loo = mean[links] - trust[:, :, None] * p
    denominator = size[links] - trust[:, :, None]
    valid = (denominator > 1.0e-4) & used[:, :, None]
    values = loo / np.maximum(denominator, 1.0e-4)
    direct = mean / np.maximum(size, 1.0e-4)
    center = direct[size[:, 0] > 1].mean(0)
    scale = direct[size[:, 0] > 1].std(0).clip(0.03)

    def pack(x, ok):
        f = np.clip((x - center) / scale, -3.0, 3.0)
        # Balance whole-piece quantities and the many bins of the
        # coarse profiles, keeping "no view" distinct from average.
        f[..., :11] *= 2.1
        return np.concatenate([ok * f, ok * 3.6], -1).astype("float32")

    return dict(
        average=pack(direct, size > 1.0e-4),
        excluded=pack(values, valid),
        weight=trust.astype(np.float32),
        exact=p,
        center=center,
        scale=scale,
    )


def build(root, style):
    t = monotonic()
    bank = Bank(root, style, Corpus(root))
    parts = bank.parts
    out = root / "loop-data" / style
    key = out / "mask.partial"
    z = np.lib.format.open_memmap(
        key, mode="w+", dtype="uint8", shape=(len(parts.row), GROUPS, N, N)
    )
    z.fill(0)
    for i in range(len(parts.row)):
        for slot in np.flatnonzero(parts.loops[i]):
            z[i, slot] = prints_of(parts.data, parts.loops_of(i, slot))
        if i % 4000 == 0:
            print(style, i, round(monotonic() - t, 1), flush=True)
    z.flush()
    outp = optical(parts, z)
    del z
    key.replace(out / "mask.npy")
    np.savez(out / "context.npz", **context(parts, outp))
    cfg = dict(
        mask=hash_of(out / "mask.npy"),
        context=hash_of(out / "context.npz"),
        bank=bank.record["sha"],
    )
    (out / "context.json").write_text(json.dumps(cfg, indent=1) + "\n")
    print(style, "done", round(monotonic() - t, 1), flush=True)


class Context:
    def __init__(self, root, style, bank, training=True):
        folder = root / "loop-data" / style
        cfg = json.loads((folder / "context.json").read_text())
        assert bank.record["sha"] == cfg["bank"] and cfg["context"] == hash_of(
            folder / "context.npz"
        )
        self.signature = hash_of(folder / "context.json")
        with np.load(folder / "context.npz") as z:
            self.mean = z["average"]
            self.trust = z["weight"]
            if training:
                self.excluded = z["excluded"]
                self.exact = z["exact"]
        if training:
            assert cfg["mask"] == hash_of(folder / "mask.npy")
            self.plates = np.load(folder / "mask.npy", mmap_mode="r")

    def query(self, keys, slot):
        # Keep the slots before and after separate even in ternary IDS.
        ix = list(keys) + [0] * (GROUPS - len(keys))
        take = np.array(ix[:slot] + ix[slot + 1 :])
        return self.mean[take].reshape(-1)

    def training(self, group):
        features = self.excluded[group.ids]
        return np.delete(features, group.slot, axis=1).reshape(len(features), -1)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", required=True, choices=STYLES)
    a = p.parse_args()
    build(a.root, a.style)
