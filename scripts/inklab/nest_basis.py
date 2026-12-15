"""Response of the original cubic drawing to changes in spacing and weight.

Basis values come only from the donor. Integrals of black occupancy give
strains which contract ink and the adjacent white at different rates.
The first channels depend on just one coordinate, preserving alignments.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
from time import monotonic

import cv2
import numpy as np

from nest_features import impression
from nest_data import Data
from pieces_data import STYLES
from sources import ROOT, hash_of

WIDTH = 16
SEPARATE = 6
GRID = 80


def integral(z):
    # Per unit of the piece. Keep both outside boundaries fixed.
    y = np.cumsum(z - z.mean(axis=-1, keepdims=True), axis=-1)
    return np.concatenate([np.zeros_like(y[..., :1]), y], -1) / z.shape[-1]


def sample(f, x, y):
    h, w = f.shape
    u = x * (w - 1)
    v = y * (h - 1)
    i = np.floor(u).astype(int).clip(0, w - 2)
    j = np.floor(v).astype(int).clip(0, h - 2)
    s = (u - i).clip(0, 1)
    t = (v - j).clip(0, 1)
    return (f[j, i] * (1 - s) + f[j, i + 1] * s) * (1 - t) + (
        f[j + 1, i] * (1 - s) + f[j + 1, i + 1] * s
    ) * t


def axis_profile(im, x, y):
    mean = im.mean(0)
    u = (x - 0.5) * 2
    v = (y - 0.5) * 2
    grid = np.linspace(0, 1, len(mean) + 1)
    # Analytic basis and cumulative foreground redistribution. Units
    # are fractions of the source extent before size correction.
    field = [
        u * u - 0.48,
        u * (1.0 - u * u) * 2,
        7 * np.interp(x, grid, integral(mean)),
        6 * np.interp(x, grid, integral(mean**2)),
    ]
    for sigma in (1.4, 4.0):
        a = cv2.GaussianBlur(mean[None, :], (0, 0), sigma)[0]
        dx = np.diff(a, prepend=0.0, append=0.0)
        field.append(-np.interp(x, grid, dx) * min(15.0, 3.0 * sigma))
    field.extend([v, u * v, v * v - 0.48, u * (v * v - 0.48)])
    for sigma in (2.0, 7.0):
        # A band of ink at a point is not necessarily typical of the
        # whole piece. Measure its excess and an outward gradient.
        band = cv2.GaussianBlur(im, (0, 0), 1.0, sigmaY=sigma, borderType=cv2.BORDER_REPLICATE)
        mass = integral(band - mean[None, :])
        field.append(6 * sample(mass, x, y))
        pad = 18
        img = cv2.copyMakeBorder(im, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0.0)
        img = cv2.GaussianBlur(img, (0, 0), sigma)
        diff = img[pad:-pad, pad - 1 : -pad] - img[pad:-pad, pad : 1 - pad]
        normal = sample(diff, x, y) * (sigma * 2.6)
        field.extend([normal, normal * u])
    return np.column_stack(field).clip(-2, 2).astype(np.float32)


def field(xy, op, meta):
    box = meta[4:8] * 0.001
    p = (xy - box[:2]) / (box[2:] - box[:2])
    ink = impression(xy, op, box, n=GRID)
    a = axis_profile(ink, p[:, 0], p[:, 1])
    b = axis_profile(ink.T, p[:, 1], p[:, 0])
    assert a.shape == (len(xy), WIDTH)
    return np.stack([a, b], 1)


def build(root, style):
    t = monotonic()
    cv2.setNumThreads(1)
    d = Data(root, style)
    a = np.concatenate([field(*d.get(int(key[0])), key) for key in d.inventory])
    assert np.all(np.isfinite(a))
    out = d.path / "basis.npy"
    np.save(out, np.rint(60 * a).clip(-120, 120).astype(np.int8))
    (d.path / "basis.json").write_text(
        json.dumps({"basis": hash_of(out), "source": d.stamp}) + "\n"
    )
    print(style, a.shape, np.std(a, (0, 1)).round(3), round(monotonic() - t, 1))


def collect(b):
    tables = []
    for d in b.data:
        cfg = json.loads((d.path / "basis.json").read_text())
        assert cfg["source"] == d.stamp and cfg["basis"] == hash_of(d.path / "basis.npy")
        tables.append(np.load(d.path / "basis.npy"))
    return np.concatenate(tables)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--style", choices=STYLES, required=True)
    args = parser.parse_args()
    build(args.root, args.style)
