"""Information available at inference: a probe card and a set of strokes.

No code point, rendering of the desired glyph, matched stroke number or
master ID is an input. Store coordinates in fractions of an em.
"""

import json
import numpy as np
from fontTools.svgLib.path import parse_path

from traces import TracePen, sample_line
from tip_body import kage_material
from tip_press_cache import CHARS, TRAIN, GOTHIC, ROLES, MAX, V, H, N, UNIT, Face, fonts
from tip_stocks import baseline

PTS = 7


def probe(root, name, sans, weight=0):
    f = Face(fonts(root)[name], N, weight=weight or None)
    a = [f.draw(c) for c in CHARS["probes"]]
    if any(b is None for b in a):
        raise ValueError("needs all 16 support prints")
    return condition(np.stack(a) / 255.0, sans)


def condition(a, sans):
    vertical = np.median(a[2, 14:44].sum(1)) / 3 * 0.65 + np.median(a[4, 17:44].sum(1)) / 2 * 0.35
    horizontal = (
        np.median(a[0, :, 14:45].sum(0)) * 0.25 + np.median(a[1, :, 16:45].sum(0)) / 3 * 0.75
    )
    p = baseline(sans)
    dv = (vertical * 100 / N - p["vert_half_w"]) / V
    dh = (horizontal * 100 / N - p["horiz_half_w"]) / H
    masses = np.array([a[b].mean() for b in (slice(0, 3), slice(3, 10), slice(10, 16))])
    return np.r_[dv, dh, vertical / 5 - 1, horizontal / 4 - 1, masses * 4 - 1, float(sans)]


def vectorize(rows):
    xyz = []
    labels = []
    for role, head, tail, svg, *_ in rows:
        p = TracePen()
        if svg:
            parse_path(svg, p)
        pts = sample_line(np.array(p.points) / 200, PTS) if p.points else np.full((PTS, 2), 0.5)
        xyz.append(pts)
        labels.append(
            [
                *[float(r == role) for r in ROLES],
                *[float(abs(head) % 100 == a) for a in (0, 7, 12, 32)],
                *[float(abs(tail) % 100 == a) for a in (0, 4, 7, 8, 13, 32)],
            ]
        )
    return np.array(xyz), np.array(labels)


def describe(rows):
    xyz, labels = vectorize(rows)
    n = len(rows)
    start = xyz[:, 0]
    tip = xyz[:, -1]
    line = tip - start
    norm = np.linalg.norm(line, axis=1)
    length = np.linalg.norm(np.diff(xyz, axis=1), axis=2).sum(1)
    u = line / norm[:, None].clip(0.001)
    lo, hi = xyz.min(1), xyz.max(1)
    centers = (hi + lo) * 0.5
    span = hi - lo
    other = np.array([length.sum() / 3.5 - 1, n / 12 - 1])
    x = np.column_stack(
        [
            labels,
            (xyz[:, [0, 3, 6]].reshape(n, -1) - 0.5) * 2,
            u,
            np.abs(u),
            span,
            norm,
            length,
            np.broadcast_to(other, (n, 2)),
        ]
    )
    # Relative positions of bounding boxes, including overlap and
    # distance across near-parallel rules.
    delta = centers[None] - centers[:, None]
    slit = np.maximum(lo[None], lo[:, None]) - np.minimum(hi[None], hi[:, None])
    rel = np.concatenate(
        [
            delta * 2,
            np.abs(delta) * 2,
            np.clip(delta * 8, -1, 1),
            np.clip(slit * 8, -1, 1),
            np.exp(-np.maximum(0, slit) * 11),
            u[None] * u[:, None],
            np.eye(n)[:, :, None],
        ],
        -1,
    )
    assert x.shape == (n, 32) and rel.shape == (n, n, 13)
    return x, rel, centers


class Table:
    def __init__(self, root, device, maximum=MAX):
        import torch

        path = root / "nibs/press"
        stock = json.loads((path / "stock.json").read_text())
        proof = json.loads((path / "proofs.json").read_text())
        self.text = stock["text"]
        self.offsets = np.array(stock["offsets"])
        self.n = np.diff(self.offsets)
        self.maximum = maximum
        assert stock["n"] == N and stock["unit"] == UNIT
        assert TRAIN == [(x["face"], x["weight"]) for x in proof["faces"]]
        with open(path / "stock.npy", "rb") as f:
            plates = np.load(f)
        self.plates = torch.as_tensor(plates, device=device)
        masks = np.load(path / "proofs.npy", mmap_mode="r")
        index = {c: i for i, c in enumerate(proof["text"])}
        masks = np.ascontiguousarray(masks[:, [index[c] for c in self.text]])
        self.proof = torch.as_tensor(masks, device=device)
        seen = set(CHARS["train"])
        used = np.array([c in seen for c in self.text])
        ok = masks.any((2, 3)) & (self.n[None] <= maximum)
        self.train = np.column_stack(np.nonzero(ok & used[None]))
        self.dev = np.column_stack(np.nonzero(ok & ~used[None]))
        values = [probe(root, name, i >= GOTHIC, w) for i, (name, w) in enumerate(TRAIN)]
        self.traits = torch.tensor(np.array(values), device=device, dtype=torch.float32)
        self.style = torch.tensor(np.arange(len(TRAIN)) >= GOTHIC, device=device, dtype=torch.long)
        self.device = device
        src = kage_material(root, set(self.text))
        layout = (len(self.text), maximum)
        x = np.zeros((*layout, 32), np.float32)
        e = np.zeros((*layout, maximum, 13), np.float32)
        h = np.zeros((*layout, 2), np.float32)
        for j, c in enumerate(self.text):
            n = self.n[j]
            if n <= maximum:
                x[j, :n], e[j, :n, :n], h[j, :n] = describe(src[c])
        self.x, self.e, self.c = [torch.as_tensor(v, device=device) for v in (x, e, h)]
        self.count = torch.as_tensor(self.n, device=device)
        self.first = torch.as_tensor(self.offsets[:-1], device=device)

    def batch(self, ids):
        import torch

        n = int(self.n[ids[:, 1]].max())
        n = (n + 3) // 4 * 4
        f, g = torch.as_tensor(ids, dtype=torch.long, device=self.device).T
        local = torch.arange(n, device=self.device)
        keep = local[None] < self.count[g, None]
        rows = self.first[g, None] + torch.where(keep, local[None], 0)
        data = self.plates[rows, self.style[f, None]]
        return (
            (self.x[g, :n], self.e[g, :n, :n], self.traits[f], keep),
            (data, self.c[g, :n]),
            self.proof[f, g].float() * (1.0 / 255),
        )
