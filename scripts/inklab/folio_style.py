"""Estimate volume cues after accounting for transcription.

Measure oriented ink coincidences at several radii. Regress out the
transcription mean, whiten within volume-and-letter cells and estimate
a low-rank covariance of changes shared across letters. This space is
learned from training volumes only. It is not the metric network.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import numpy as np

from folio_data import training_set, folder, load
from sources import ROOT, hash_of

ANGLES = [(0, 1), (1, 1), (1, 0), (1, -1)]
OTHER = [(1, 2), (2, 1), (2, -1), (1, -2)]
OFFSETS = [(a * s, b * s) for s in (1, 2, 4, 7, 11, 17) for a, b in ANGLES] + [
    (a * s, b * s) for s in (1, 2, 4, 7) for a, b in OTHER
]
FEATURES = (
    [
        "density",
        "soft",
        "hard",
        "true",
        "light",
        "cx",
        "cy",
        "wx",
        "wy",
        "slant",
        "ratio",
        "radius",
        "skew_x",
        "skew_y",
        "tops",
        "sides",
        "align_h",
        "align_v",
        "tilt_h",
        "tilt_v",
        "center",
        "spread",
        "diff_x",
        "diff_y",
    ]
    + [f"ink_{a}_{b}" for a, b in OFFSETS]
    + [f"half_{a}_{b}" for a, b in OFFSETS[:16]]
)


def moment(a):
    u = np.linspace(-1, 1, a.shape[1], dtype="float32")
    f = a @ u
    d2 = (a @ (u * u) - f * f).clip(0.001)
    return f, d2**0.5, (a @ (u**3) - f**3 - 3 * f * d2) / (d2 + 0.04) ** 1.5


def observed(matrix):
    x = matrix.astype("float32") / 255

    def sum2(s):
        return s.sum((1, 2))

    def pair(a, b):
        return np.einsum("ijk,ijk->i", a, b)

    weight = sum2(x).clip(min=1)
    hard = (x >= 0.5).astype("float32")
    pure = pair(x, x)
    a = x.sum(1) / weight[:, None]
    b = x.sum(2) / weight[:, None]
    cx, sx, skx = moment(a)
    cy, sy, sky = moment(b)
    pos = np.linspace(-1, 1, 64, dtype="float32")
    mixed = (np.einsum("ijk,jk->i", x, np.outer(pos, pos)) / weight - cx * cy) / (sx * sy + 0.012)
    outer = (abs(pos) > 0.68).astype("float32")
    u = np.diff(a, 1)
    v = np.diff(b, 1)
    z = np.minimum(a, b).sum(1)
    radial = pos**2 + (pos**2)[:, None] < 0.14
    stroke = np.einsum("ijk,jk->i", x, radial.astype(np.float32)) / weight
    signals = [
        weight / (64**2),
        1 - pure / weight,
        sum2(hard) / weight,
        sum2(x > 0.92) / weight,
        sum2((x > 0.04) & (x < 0.25)) / weight,
        cx,
        cy,
        sx,
        sy,
        mixed,
        np.log(sx / sy),
        sx * sy,
        skx,
        sky,
        b @ outer,
        a @ outer,
        np.sqrt((b * b).sum(1)),
        np.sqrt((a * a).sum(1)),
        abs(u).sum(1),
        abs(v).sum(1),
        stroke,
        z,
        abs(a[:, ::-1] - a).sum(1),
        abs(b[:, ::-1] - b).sum(1),
    ]
    for val, offsets, total in [(x, OFFSETS, pure), (hard, OFFSETS[:16], sum2(hard))]:
        for dy, dx in offsets:
            left = val[:, : 64 - dy, max(0, -dx) : 64 - max(0, dx)]
            right = val[:, dy:, max(dx, 0) : 64 - max(0, -dx)]
            signals.append(pair(left, right) / total.clip(min=1))
    assert len(signals) == len(FEATURES)
    return np.stack(signals, 1).astype(np.float32)


def measure(x):
    original = x.shape[:-2]
    a = x.reshape(-1, 64, 64)
    return np.concatenate([observed(a[i : i + 256]) for i in range(0, len(a), 256)]).reshape(
        *original, -1
    )


def compute(root, data):
    val = folder(root) / "features.npy"
    meta = val.with_suffix(".json")
    from folio_data import read

    if val.exists() and meta.exists():
        s = read(meta)
        if s["key"] == data["key"] and s["features"] == FEATURES and s["sha"] == hash_of(val):
            return np.load(val)
    t = monotonic()
    x = data["x"]
    rows = np.empty((len(x), len(FEATURES)), np.float32)
    for i in range(0, len(x), 2048):
        rows[i : i + 2048] = measure(x[i : i + 2048])
        if i % 32768 == 0:
            print(i, len(x), round(monotonic() - t, 1), flush=True)
    np.save(val, rows)
    meta.write_text(json.dumps(dict(key=data["key"], features=FEATURES, sha=hash_of(val))) + "\n")
    return rows


def grouped(x, idx, size):
    count = np.bincount(idx, minlength=size)
    total = np.stack([np.bincount(idx, v, minlength=size) for v in x.T]).T
    return total / count.clip(1)[:, None], count


class Space:
    def __init__(self, root):
        with np.load(folder(root) / "palette.npz") as z:
            for k in z:
                self.__dict__[k] = z[k]

    def standard(self, f, labels):
        return ((f - self.base[labels]) / self.sd).clip(-4.0, 4.0)

    def encode(self, f, labels):
        return self.standard(f, labels) @ self.projection

    def project(self, x, y):
        return self.encode(measure(x), y)

    def evidence(self, emb):
        avg = emb.mean(-2)
        n = emb.shape[-2]
        eigen = (self.eigen - 1 / 100).clip(0.001)
        # Partial pooling. Style is a shared direction plus instance noise.
        return avg * (eigen / (eigen + 1 / n))

    def probabilities(self, emb, temperature=2.0):
        a = self.evidence(emb)
        dist = ((a[..., None, :] - self.centroid) ** 2).sum(-1)
        score = -dist * min(emb.shape[-2], 24) / (2.0 * temperature)
        u = np.exp(score - score.max(-1, keepdims=True))
        return u / u.sum(-1, keepdims=True)


def learn(root, x, labels, b, rank=16):
    names, index = np.unique(b, return_inverse=True)
    m, n = int(max(labels)) + 1, len(names)
    # Weight book contributions roughly equally within a label. Very
    # sparse cells have high variance and are shrunk toward their peers.
    cell = labels * n + index
    avg, freq = grouped(x, cell, m * n)
    freq = freq.reshape(m, n)
    avg = avg.reshape(m, n, -1)
    merit = freq / (freq + 5.0)
    base = np.sum(merit[..., None] * avg, 1) / merit.sum(1).clip(0.01)[:, None]
    base[0] = base[1:].mean(0)
    sd = (x - base[labels]).std(0).clip(0.0005)
    residual = ((x - base[labels]) / sd).clip(-4.0, 4.0)
    d = sd.shape[0]
    grouped_res, counts = grouped(residual, cell, m * n)
    cov = np.zeros((d, d))
    for i in range(0, len(cell), 8192):
        diff = residual[i : i + 8192] - grouped_res[cell[i : i + 8192]]
        cov += diff.T @ diff
    cov /= len(cell) - np.sum(counts > 0)
    e, h = np.linalg.eigh(cov)
    white = (h * (e.clip(0.0) * 0.94 + 0.06) ** -0.5) @ h.T
    # Character-balanced volume offsets with a cap on individual label mass.
    weights = freq / (freq + 8.0)
    alpha = weights / weights.sum(0).clip(0.01)[None]
    loc = (grouped_res.reshape(m, n, d) * alpha[..., None]).sum(0)
    center = loc.mean(0)
    base += center * sd
    loc -= center
    _, s, vt = np.linalg.svd(loc @ white, full_matrices=False)
    proj = white @ vt[:rank].T
    eig = s[:rank] ** 2 / (n - 1)
    result = dict(
        base=base, sd=sd, projection=proj, centroid=loc @ proj, eigen=eig, loadings=vt[:rank]
    )
    np.savez(
        folder(root) / "palette.npz",
        books=names,
        features=FEATURES,
        **{k: v.astype("float32") for k, v in result.items()},
    )
    print("book variance per direction", np.round(eig, 3), flush=True)


def check(root):
    space = Space(root)
    data, _ = load(root, "val", True)
    vals = space.project(data["x"], data["sy"])
    other = space.project(data["extra"], data["sy"])
    q = data["kind"] == 0
    query = space.project(data["ink"][q], data["y"][q]).reshape(7, -1, vals.shape[-1])
    for n in [1, 4, 8, 16]:
        est = space.evidence(vals[:, data["order"][:n]])
        unc = space.probabilities(vals[:, data["order"][:n]])
        a = unc @ space.centroid
        for x in [other, query]:
            y = x.mean(1)

            def assess(b):
                diff = ((y[:, None] - b[None]) ** 2).sum(-1)
                return int((diff.argmin(1) == np.arange(len(diff))).sum()), round(
                    float(diff.trace() / np.sum(y * y)), 3
                )

            print("val", n, x.shape[1], assess(est), assess(a), flush=True)
    print("top", space.books[unc.argmax(1)], "mass", unc.max(1).round(2), flush=True)


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if not a.check:
        data = training_set(a.root)
        x = compute(a.root, data)
        learn(a.root, x, data["y"][:, 0], data["b"])
    check(a.root)
