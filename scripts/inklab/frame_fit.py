"""Fit the dimensions, exposed white and optical weight of nested parts.

A style-specific empirical rectangle is the prior. Share the responses to
the incoming ink across frames using multivariate robust regression. Where
the training contour assignment failed, fitting weights become very small.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from cubic import Contours, samples
from frame_data import rectangle, mask, OP
from pieces_data import STYLES
from sources import ROOT, FACES, fonts, hash_of


def load_frames(root, style):
    return json.loads((root / "frames" / (style + ".json")).read_text())


def area(loops):
    value = 0.0
    for p in loops:
        q = np.roll(p, -1, axis=0)
        value += float(np.sum(p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1], dtype=np.float64))
    return max(0.05, 0.5 * abs(value))


def read_frame(face, record):
    letters = face.read(record["letter"])
    return [letters[i] for i in record["rings"]]


def place_in(slot, bounds):
    return slot + np.tile((slot[2:] - slot[:2]) / 116.0, 2) * (
        bounds - np.array([6.0, 6.0, 122.0, 122.0])
    )


def model_bounds(slot, xy):
    return place_in(np.asarray(slot), xy)


def extent(rect):
    return np.maximum(1.0e-4, rect[..., 2:] - rect[..., :2])


def describe(paths):
    loops = samples(paths)
    p = np.vstack(loops)
    b = rectangle(p)
    return b, area(loops), mask(loops)


def prototype(rows):
    x = np.stack([r["to"] for r in rows])
    y = np.stack([r["from"] for r in rows])
    # Invert the initial estimate, then take a median in frame coordinates.
    width = extent(x) * 116.0 / extent(y).clip(23.0, 150.0)
    start = x[:, :2] - (y[:, :2] - 6) * width / 116.0
    rect = np.column_stack((start, start + width))
    z = np.median(rect, axis=0)
    z = np.clip(z, 0.0, 128.0)
    return z


def assemble(slot, b0, g0, img, style, key):
    initial = place_in(slot, b0)
    sx, sy = extent(slot) / 116.0
    area0 = extent(b0).prod()
    occupancy = g0 / area0
    a = img.astype("float32") / 255.0
    dx = np.abs(np.diff(a, axis=1, prepend=0.0, append=0.0)).sum() * 0.5
    dy = np.abs(np.diff(a, axis=0, prepend=0.0, append=0.0)).sum() * 0.5
    # Ink that must be shared when compressing along each axis.
    predicted = sy * dx + sx * dy
    fraction = predicted / max(0.001, dx + dy)
    mass = g0 * fraction
    u, v = np.indices(img.shape, dtype="float32")

    def span(pos):
        center = (a * pos).sum() / a.sum()
        d = pos - center
        rms = np.sqrt((a * d * d).sum() / a.sum())
        return [(center - 63.5) / 24, rms / 32]

    widths = [g0 / max(1.0, dx) / 12, g0 / max(1.0, dy) / 12, dx / (dx + dy)]
    cells = a.reshape(4, 32, 4, 32).mean((1, 3)).ravel()
    position = np.r_[*(span(q) for q in (v, u)), (b0 - [6, 6, 122, 122]) / 16]
    prop = np.r_[
        np.log(g0 / 2100.0), np.log(max(0.001, occupancy)), np.log((dx + dy) / 350), widths
    ]
    basis = np.r_[sx, sy, style]
    kind = np.array([float(k == key[0]) for k in OP])
    t = position + 0.0
    x = np.r_[
        position * 1.7,
        prop,
        cells,
        basis,
        slot / 128,
        kind * 1.3,
        np.outer(np.r_[sx - 0.72, sy - 0.72, style - 0.5, kind * 0.5], np.r_[prop, t]).ravel(),
    ]
    return initial, mass, x


def examples(root, style):
    data = load_frames(root, style)
    j = STYLES.index(style)
    font = Contours(fonts(root)[FACES["content"][j]])
    inputs = []
    slots = {}
    for k, cases in data.items():
        group = []
        for r in cases["cases"]:
            allpaths = font.read(r["letter"])
            inner = [p for i, p in enumerate(allpaths) if i not in r["rings"]]
            source = font.read(r["inside"])
            if not inner or not source:
                continue
            b0, g0, img = describe(source)
            b1 = np.array(r["box"])
            g1 = area(samples(inner))
            purity = r["inner_score"]
            # A mask that is most likely unrelated is not supervision.
            if purity < 0.45 or min(extent(b0)) < 2:
                continue
            group.append(
                {
                    "to": b1,
                    "from": b0,
                    "before": g0,
                    "after": g1,
                    "alpha": img,
                    "id": r["letter"],
                    "quality": np.clip((purity - 0.45) / 0.43, 0.07, 1.0)
                    * np.clip((r["similarity"] - 0.21) / 0.48, 0.12, 1.0),
                }
            )
        rect = prototype(group)
        slots[k] = rect.tolist()
        for row in group:
            box, mass, x = assemble(rect, row["from"], row["before"], row["alpha"], j, k)
            y = np.r_[row["to"] - box, 24.0 * np.log(row["after"] / mass)]
            inputs.append((np.r_[x], y, row["quality"], row["id"], k))
    font.close()
    return inputs, slots


def fit(x, y, quality):
    mean = x.mean(0)
    std = np.maximum(x.std(0), 0.18)
    z = (x - mean) / std
    X = np.column_stack((z, np.ones(len(z)) * 8))
    w = quality.copy()
    for _ in range(10):
        C = X.T * w
        weights = np.linalg.solve(C @ X + np.eye(X.shape[1]) * 94.0, C @ y)
        residual = y - X @ weights
        scale = np.sqrt(np.mean((residual / [3.0, 3.0, 3.0, 3.0, 2.5]) ** 2, axis=1))
        w = quality / (1.0 + (scale * 0.72) ** 2) ** 0.9
    print(
        "fit",
        len(x),
        "weight sum",
        round(w.sum()),
        "mae",
        abs(residual).mean(0).round(2),
        "median",
        np.median(abs(residual), axis=0).round(2),
    )
    return dict(mean=mean, scale=std, weights=weights)


def predict(params, state, x):
    prior, mass = state
    z = (x - params["mean"]) / params["scale"]
    y = np.r_[z.clip(-4, 4.0), 8] @ params["weights"]
    box = prior + y[:4].clip(-10.0, 10.0)
    box[:2] = box[:2].clip(0.0, 121.0)
    box[2:] = np.maximum(box[:2] + 1.0, box[2:].clip(7.0, 128.0))
    mass *= np.exp(np.clip(y[4] / 24.0, -0.48, 0.32))
    return box, mass


def run(root):
    folder = root / "frames"
    values = []
    prior = {}
    for style in STYLES:
        rows, slots = examples(root, style)
        prior[style] = slots
        values.extend(rows)
    x, y, w, src, group = map(np.asarray, zip(*values))
    out = fit(x, y, w)
    np.savez(folder / "regression.npz", **out)
    function = dict(
        prior=prior,
        train=len(src),
        sha=hash_of(folder / "regression.npz"),
        data=hash_of(folder / "parts.json"),
    )
    (folder / "placement.json").write_text(
        json.dumps(function, ensure_ascii=False, indent=1) + "\n"
    )
    for k in sorted(set(group)):
        print(k, (group == k).sum(), np.round(prior["mincho"][k], 1), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    run(**vars(ap.parse_args()))
