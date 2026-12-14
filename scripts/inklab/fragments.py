"""Induce a dictionary of two-part divisions using only finished impressions.

The letters listed in an IDS are *labels*. This program never loads the
corresponding stand-alone font glyphs to decide how to cut a training row.
Infer one of several boundaries for each training ideograph. Occurrences of
the same role in other contexts vote for consistent appearance after the
white margin has been removed. Two cuts vote for compatible placements.
"""

import argparse
from functools import partial
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic
import json

import cv2
import numpy as np

from pieces_data import Pieces, STYLES
from pieces_seam import bounds, crop
from role_data import make_index
from sources import ROOT, hash_of

cv2.setNumThreads(1)
S = 128
X = np.arange(S)


def divisions(a):
    # Keep connected strokes together. A higher threshold resolves narrow
    # white apertures that antialiasing closed at 50% coverage.
    for th in (116, 191):
        n, labels, stat, center = cv2.connectedComponentsWithStats((a >= th).astype("uint8"), 8)
        ids = np.flatnonzero(stat[1:, 4] >= 3) + 1
        if len(ids) < 2:
            continue
        order = ids[np.argsort(center[ids, 0])]
        keep = np.zeros(n, "uint8")
        keep[ids] = 1
        _, components = cv2.distanceTransformWithLabels(
            1 - keep[labels], cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_CCOMP
        )
        rank = np.zeros(n, "int32")
        rank[order] = np.arange(len(order))
        table = np.zeros(components.max() + 1, "int32")
        on = keep[labels] > 0
        table[components[on]] = rank[labels[on]]
        field = table[components]
        for k in range(1, len(order)):
            if center[order[k - 1], 0] < 111 and center[order[k], 0] > 16:
                yield field < k, 0 if th == 116 else 1
    profile = a.sum(0) / 255.0
    span = np.flatnonzero(profile > 1.0)
    x0, x1 = int(span[0]), int(span[-1])
    center = (x0 + x1 + 1) // 2
    yield X[None, :] < center, 2
    for edge_left, r in [(9, 48), (43, 78), (72, 119)]:
        u = max(edge_left, x0 + 5)
        v = min(r, x1 - 4)
        if v <= u:
            continue
        j = u + np.argmin(profile[u:v])
        # Artificial cuts remain available to estimate the layout, but
        # candidates which sever a vector contour are discarded later.
        yield X[None, :] < j, 2


def descriptor(img, box):
    p = crop(img, box)
    r = cv2.resize(p, (15, 15), interpolation=cv2.INTER_AREA).astype("float32")
    v = cv2.GaussianBlur(r, (5, 5), 0.69)
    v = np.concatenate([v.ravel(), v.mean(0) * 1.9, v.mean(1) * 1.9])
    v = v / max(1.0e-6, float(np.linalg.norm(v)))
    # Preserve some evidence about repeated strokes despite size differences.
    run = []
    for y in (r, r.T):
        f = np.abs(np.diff(y, axis=1, prepend=0, append=0)).sum(1) / 510.0
        run.extend(f)
    run = np.array(run, dtype="float32")
    run *= 0.40 / max(0.01, float(np.linalg.norm(run)))
    return np.r_[v, run].astype(np.float32)


def seam_price(a, mask, method):
    # Charge for crossing ink in either direction. This term should be
    # negligible if the seam never crosses a stroke. Antialiasing alone
    # adds little to the penalty.
    cut = 0.0
    for ax in (0, 1):
        y, x = np.nonzero(np.diff(mask, axis=ax))
        strength = np.minimum(a[y, x], a[y + int(ax == 0), x + int(ax == 1)])
        cut += np.square(strength.astype("float32") / 255.0).sum()
    return 0.006 + min(0.143, 0.008 * cut)


def partitions(a, describe=True, proposals=None):
    seen = set()
    for mask, method in divisions(a) if proposals is None else proposals:
        left = a * mask
        key = left.tobytes()
        if key in seen:
            continue
        seen.add(key)
        right = a - left
        b = np.stack([bounds(left), bounds(right)])
        if (b[:, 2:] - b[:, :2]).min() < 2 or left.sum() < 2000 or right.sum() < 2000:
            continue
        gap = b[1, 0] - b[0, 2]
        mid = (b[0, 2] + b[1, 0]) * 0.5
        if not 10 <= mid <= 118:
            continue
        height = np.minimum((b[:, 3] - b[:, 1]) / 77.0, 1.0)
        # Mild priors on white between the two sides, and transverse extent.
        price = [0, 0.018, 0.126][method] if method < 3 else seam_price(a, mask, method)
        unary = (
            0.06 * height.sum()
            - 0.0012 * abs(mid - 57.0)
            - 0.0045 * max(0.0, -gap - 3.0)
            - 0.0017 * max(0.0, gap - 5.0)
            - price
        )
        vec = (
            np.stack([descriptor(im, box) for im, box in zip([left, right], b)])
            if describe
            else None
        )
        yield float(unary), b, vec, method, left


def worker(root, style, limit):
    start = monotonic()
    data = Pieces(root)
    rows = data.rows["train"]
    path = root / "role-parts"
    group = path / style
    group.mkdir(exist_ok=True, parents=True)
    k = STYLES.index(style)
    unary = []
    boxes = []
    desc = []
    flags = []
    offset = [0]
    for i, (ch, q, _) in enumerate(rows[: limit or None]):
        image = data.get(k, ch)[..., 0]
        if q[0] == "⿱":
            image = image.T
        for u, b, v, m, part in partitions(image):
            unary.append(u)
            boxes.append(b)
            desc.append(v)
            flags.append(m)
        if offset[-1] == len(unary):
            raise ValueError((i, ch, q))
        offset.append(len(unary))
        if (i + 1) % 2000 == 0:
            print(style, i + 1, len(unary), round(monotonic() - start, 1), flush=True)
    np.savez(
        group / "choices.npz",
        u=np.array(unary, dtype=np.float32),
        box=np.asarray(boxes, np.float32),
        vec=np.array(desc, dtype="float16"),
        method=np.array(flags, np.int8),
        offset=np.array(offset, dtype=np.int32),
    )
    print(style, len(rows[: limit or None]), len(unary), round(monotonic() - start, 1), flush=True)


def main(root, workers, limit, step):
    if step in ("all", "prepare"):
        with ProcessPoolExecutor(max_workers=workers) as pool:
            list(pool.map(partial(worker, root, limit=limit), STYLES))
    if step in ("all", "learn"):
        agree(root, limit)
    if step in ("all", "write"):
        with ProcessPoolExecutor(max_workers=workers) as pool:
            list(pool.map(partial(recover, root, limit=limit), STYLES))
    if step == "audit":
        audit(root)


# Positions are in a rotated coordinate system for top–bottom compounds.
# The other cut is the companion Noto style of the same training row.
class Votes:
    def __init__(self, path, k, z, count):
        self.base = path / (k if isinstance(k, str) else STYLES[k])
        with np.load(self.base / "choices.npz") as f:
            self.offset = f["offset"]
            self.v = f["vec"].astype(np.float32)
            self.box = f["box"]
            self.unary = f["u"]
            self.kind = f["method"]
        self.from_row = np.repeat(np.arange(len(z)), np.diff(self.offset))
        assert len(self.offset) == len(z) + 1
        self.z = z
        self.count = count
        self.update(self.unary, 0.05)

    def update(self, scores, tau):
        a = self.offset[:-1]
        m = scores - np.maximum.reduceat(scores, a)[self.from_row]
        probs = np.exp(m / tau)
        self.prob = probs / np.add.reduceat(probs, a)[self.from_row]
        self.pick = np.minimum.reduceat(np.where(m >= 0, np.arange(len(m)), len(m)), a)
        assert np.max(self.pick) < len(self.unary)
        self.mean = np.add.reduceat(self.box * self.prob[:, None, None], a, axis=0)

    def support(self, other):
        z = self.z
        score = self.unary.copy()
        if other is not None:
            coord = np.abs(self.box - other.mean[self.from_row])
            penalty = np.minimum(coord, [15.0, 12.0, 15.0, 12.0]).mean((1, 2))
            score -= 0.010 * penalty
        self.central = np.zeros((len(score), 2), np.float32)
        weights = np.maximum(self.count[z] - 1, 0).astype(np.float32)
        for side in (0, 1):
            v = self.v[:, side]
            center = np.add.reduceat(v * self.prob[:, None], self.offset[:-1], axis=0)
            summed = np.zeros((len(self.count), v.shape[-1]), np.float32)
            np.add.at(summed, z[:, side], center)
            remainder = summed[z[:, side]] - center
            remainder /= np.maximum(1.0e-6, np.linalg.norm(remainder, axis=1, keepdims=True))
            q = weights[:, side]
            a = self.mean[:, side]
            total = np.zeros((len(self.count), 4), np.float32)
            np.add.at(total, z[:, side], a)
            prior = (total[z[:, side]] - a) / np.maximum(1.0, q[:, None])
            p = np.minimum(np.abs(self.box[:, side] - prior[self.from_row]), 20.0).mean(1)
            u = np.einsum("ij,ij->i", v, remainder[self.from_row]) / 1.16
            g = (q / (q + 1.5)) ** 0.45
            score += (u * 0.73 - 0.006 * p) * g[self.from_row]
            self.central[:, side] = np.where(q[self.from_row] > 0, u, 0.58)
        return score.astype("float32")

    def save(self, rows, destination=None):
        dest = destination or self.base
        dest.mkdir(exist_ok=True, parents=True)
        a = self.pick
        loc = a - self.offset[:-1]
        box = self.box[a]
        quality = self.central[a]
        pick = self.prob[a]
        method = self.kind[a]
        with np.load(self.base / "choices.npz") as f:
            vector = f["vec"][a]
        np.savez(
            dest / "model.npz",
            box=box,
            index=loc,
            quality=quality,
            confidence=pick,
            method=method,
            desc=vector,
        )
        print(
            self.base.name,
            "sources",
            np.bincount(method),
            "confidence",
            np.round(np.quantile(pick, [0.02, 0.1, 0.5, 0.9]), 4),
            "support",
            np.round(np.quantile(quality, [0.02, 0.1, 0.5, 0.9]), 4),
            flush=True,
        )


def agree(root, limit=0):
    start = monotonic()
    data = Pieces(root)
    path = root / "role-parts"
    rows = data.rows["train"][: limit or None]
    terms, index, z, count = make_index(rows)
    sides = [Votes(path, k, z[:, 1:], count) for k in (0, 1)]
    initial = [s.pick for s in sides]
    for j, tau in enumerate([0.061, 0.047, 0.036, 0.029, 0.023, 0.019, 0.016, 0.014, 0.013]):
        old = [v.pick for v in sides]
        values = [s.support(sides[1 - i]) for i, s in enumerate(sides)]
        for s, v in zip(sides, values, strict=True):
            s.update(v, tau)
        print(
            j,
            "change",
            [(s.pick != x).sum() for s, x in zip(sides, old)],
            "since start",
            [(s.pick != x).sum() for s, x in zip(sides, initial)],
            round(monotonic() - start, 1),
            flush=True,
        )
    for i, s in enumerate(sides):
        s.support(sides[1 - i])
        s.save(rows)
    d = abs(sides[0].box[sides[0].pick] - sides[1].box[sides[1].pick]).max((1, 2))
    print("cut disagreement", np.quantile(d, [0.5, 0.8, 0.9, 0.95, 0.99]), flush=True)
    cfg = dict(
        origin=hash_of(data.folder / "ids.json"),
        count=len(rows),
        terms=len(terms) - 2,
        styles={k: hash_of(path / k / "model.npz") for k in STYLES},
        no_standalone=True,
    )
    (path / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")


def recover(root, style, limit, vocabulary="role-parts"):
    start = monotonic()
    data = Pieces(root)
    rows = data.rows["train"][: limit or None]
    path = root / vocabulary / style
    with np.load(path / "model.npz") as f:
        ids = f["index"]
        b = f["box"]
    assert len(ids) == len(rows)
    k = STYLES.index(style)
    target = path / "mask.npy"
    out = np.lib.format.open_memmap(
        target.with_suffix(".tmp"), mode="w+", shape=(len(ids), 128, 16), dtype=np.uint8
    )
    for i, (c, q, _) in enumerate(rows):
        x = data.get(k, c)[..., 0]
        if q[0] == "⿱":
            x = x.T
        chosen = next(r for j, r in enumerate(partitions(x, False)) if j == ids[i])
        assert np.array_equal(chosen[1], b[i])
        out[i] = np.packbits(chosen[4] > 0, axis=1)
        if i % 4000 == 0:
            print(style, i, round(monotonic() - start, 1), flush=True)
    out.flush()
    del out
    target.with_suffix(".tmp").replace(target)


def audit(root, vocabulary="role-parts"):
    # The older algorithm had access to the isolated parts. Compare *after*
    # freezing the whole-character estimates. Neither is a human annotation.
    data = Pieces(root)
    rows = data.rows["train"]
    _, _, z, count = make_index(rows)
    path = root / vocabulary
    for k, style in enumerate(STYLES):
        with np.load(data.folder / (style + "-boxes.npz")) as f:
            reference = f["box"]
        with np.load(path / style / "model.npz") as f:
            d = abs(f["box"] - reference).max((1, 2))
            s = f["confidence"]
        print(style, "max edge error <= 3 px")
        for title, where in [
            ("all", np.ones(len(rows), bool)),
            ("single", count[z[:, 1:]].min(1) == 1),
            ("common", count[z[:, 1:]].min(1) >= 10),
            ("high", s > 0.85),
            ("low", s < 0.5),
            ("lr", [q[0] == "⿰" for c, q, _ in rows]),
            ("tb", [q[0] == "⿱" for c, q, _ in rows]),
        ]:
            print(title, len(d[where]), round(float(np.mean(d[where] <= 3)), 5))
        print("examples", " ".join(c for i, (c, q, _) in enumerate(rows) if d[i] > 24)[:100])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--step", choices=["all", "prepare", "learn", "write", "audit"], default="all")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    main(**vars(ap.parse_args()))
