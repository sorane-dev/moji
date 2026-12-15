"""Common cubic controls for each connected shape of a Japanese syllable.

Knots and corners are selected once within a form, in the body of the mean
drawing. The periodic Hermite fit is linear in the registered observations.
Consequently center and all learned variations share their point numbering,
including at a letter's joins. No bitmap tracing or pen alphabet is needed.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import numpy as np
from scipy.linalg import solve

from atlas_curves import knots, turns
from panel_context import write, read_json
from kana_atlas import load, compatible
from kana_data import index
from sources import ROOT, hash_of

FOLDER = "kana-cubic"


def ring(samples, code, detail):
    # samples includes the mean as well as independent directions.
    p = samples[0]
    idx, sharp = knots(p, detail)
    contours = p + np.einsum("id,dnj->inj", code, samples[1:])
    # A pointed terminal can turn into a shallow curve in the average.
    # Allow separate tangents where a large fraction show a strong turn.
    turns1 = np.stack([turns(x, 2) for x in contours])
    evidence = (turns1 > 1.12).mean(0)
    idx = set(idx)
    for k in np.argsort(-evidence, kind="stable"):
        if evidence[k] < 0.40:
            break
        j = min(idx, key=lambda i: (min(abs(k - i), len(p) - abs(k - i)), i))
        if min(abs(k - j), len(p) - abs(k - j)) <= 1:
            sharp[j] = True
        else:
            idx.add(k)
            sharp[k] = True
    idx = np.asarray(sorted(idx))
    sharp = sharp[idx]
    n = len(idx)
    incoming = n + np.arange(n)
    outgoing = incoming.copy()
    outgoing[sharp] = 2 * n + np.arange(sharp.sum())
    m = n * 2 + sharp.sum()
    start = idx[0]
    idx -= start
    data = np.roll(samples, -start, axis=1)
    base = data[0]
    width = np.linalg.norm(np.roll(base, -1, axis=0) - base, axis=1)
    arc = np.r_[0, width.clip(0.05).cumsum()]
    steps = np.diff(np.r_[idx, len(p)])
    span = np.diff(arc[np.r_[idx, len(p)]])
    section = np.repeat(np.arange(n), steps)
    next_section = (section + 1) % n
    t = (arc[:-1] - arc[idx[section]]) / span[section]
    u = 1.0 - t
    row = np.arange(len(section))
    a = np.zeros((len(p), m))
    a[row, section] = u * u * (1 + 2 * t)
    a[row, next_section] = t * t * (1 + 2 * u)
    a[row, outgoing[section]] = span[section] * u * u * t
    a[row, incoming[next_section]] = -span[section] * u * t * t
    weight = (0.77 + 0.23 * width.clip(0, 3))[:, None]
    weight[idx] += np.where(sharp, 2.6, 0.14)[:, None]
    normal = a.T @ (weight * a)
    fields = data.transpose(1, 0, 2).reshape(len(p), -1)
    b = a.T @ (weight * fields)
    nxt = (np.arange(n) + 1) % n
    chord = (fields[idx[nxt]] - fields[idx]) / span[:, None]
    for j in (outgoing, incoming[nxt]):
        strength = (0.145 + 0.88 / steps**1.45) * span.clip(0, 3)
        normal[j, j] += strength
        b[j] += strength[:, None] * chord
    c = solve(normal + np.eye(m) * 1.0e-8, b, assume_a="pos", check_finite=False)
    points = c[:n]
    # Store start and the two handles, with the next segment supplying
    # the endpoint. Shared tangents have a fixed ratio of handle lengths.
    controls = np.stack(
        [
            points,
            points + c[outgoing] * (span[:, None] / 3.0),
            points[nxt] - c[incoming[nxt]] * (span[:, None] / 3.0),
        ],
        1,
    )
    controls = controls.reshape(n, 3, len(samples), 2).transpose(2, 0, 1, 3)
    err = (a @ c - fields).reshape(len(p), len(samples), 2)
    return controls, sharp, float(np.linalg.norm(err[:, 0], axis=-1).mean())


def paths(x, sizes):
    assert sum(sizes) == len(x) and x.shape[1:] == (3, 2)
    return [
        (
            ("moveTo",) + ("curveTo",) * len(a) + ("closePath",),
            np.concatenate([a.reshape(-1, 2), a[:1, 0]]),
        )
        for a in np.split(x, np.cumsum(sizes)[:-1])
    ]


def dequantize(data, scale):
    return data.astype(float) * scale[..., None, None, None]


def compile_form(atlas, c, item, detail):
    bank = atlas.basis(item["id"])
    mean = atlas.rules.mean[index(c)[0]]
    return compile_basis(bank, mean, item, detail)


def compile_basis(bank, mean, item, detail):
    """Fit a registered drawing with its own measurement population."""
    scale = np.exp(mean[3:5]) * 128.0
    coords = np.concatenate([bank["center"][None], bank["basis"]]).astype(float) * scale
    counts = bank["n"]
    result = [
        ring(batch, bank["code"], detail)
        for batch in np.split(coords, np.cumsum(counts)[:-1], axis=1)
    ]
    size = [len(corners) for _, corners, _ in result]
    shape = np.concatenate([s for s, _, _ in result], 1) / scale
    units = np.maximum(1.0e-5, np.max(np.abs(shape), axis=(1, 2, 3))) / 32760.0
    encoded = np.rint(shape / units[:, None, None, None]).astype("<i2")
    quantized = dequantize(encoded, units)
    target = mean[1:3] * 128.0

    # Cases with very low support can fold even at the mean. Retain
    # fallback coordinates in the same space, never an extra master.
    def acceptable(z):
        x = (quantized[0] + np.einsum("i,inkd->nkd", z, quantized[1:])) * scale + target
        return compatible(paths(x, size), item["topology"])

    seed = np.zeros(item["dim"])
    valid = acceptable(seed)
    if not valid:
        for pos in np.argsort(np.linalg.norm(bank["code"], axis=-1)):
            test = bank["code"][pos]
            if acceptable(test):
                seed = test
                break
        else:
            raise ValueError(f"no stable example {item['id']}")
    note = dict(
        tag=item["id"],
        lengths=size,
        corners=np.where(np.concatenate([s for _, s, _ in result]))[0].tolist(),
        signature=item["topology"],
        sources=item["classes"],
        units=units.tolist(),
        neutral=seed.tolist(),
        center=valid,
        error=max(float(err) for _, _, err in result),
    )
    return note, encoded, bank["code"]


def build(root, out, detail):
    atlas = load(root)
    start = monotonic()
    shapes = {}
    tables = {}
    for c, rows in atlas.cfg["letters"].items():
        line = shapes[c] = []
        for item in rows:
            meta, values, codes = compile_form(atlas, c, item, detail)
            tag = meta["tag"]
            tables[tag] = values
            tables[tag + "-codes"] = codes
            line.append(meta)
    entries = sum(shapes.values(), [])
    out.mkdir(parents=True, exist_ok=True)
    file = out / "splines.npz"
    np.savez_compressed(file, **tables)
    inventory = dict(
        version=1,
        detail=detail,
        registration=atlas.version,
        rules=hash_of(root / "kana/rules.npz"),
        sha=hash_of(file),
        forms=shapes,
    )
    write(out / "splines.json", inventory)
    print(
        len(shapes),
        len(entries),
        "cubic segments",
        sum(sum(r["lengths"]) for r in entries),
        "corners",
        sum(len(r["corners"]) for r in entries),
        "max error",
        max(r["error"] for r in entries),
        "exceptions",
        [r["tag"] for r in entries if not r["center"]],
        file.stat().st_size,
        round(monotonic() - start, 2),
        flush=True,
    )


class Library:
    def __init__(self, root, folder=None):
        folder = folder or root / FOLDER
        self.cfg = read_json(folder / "splines.json")
        self.stamp = hash_of(folder / "splines.json")
        assert self.cfg["sha"] == hash_of(folder / "splines.npz")
        self.forms = self.cfg["forms"]
        self.controls = {}
        self.codes = {}
        with np.load(folder / "splines.npz") as z:
            for series in self.forms.values():
                for item in series:
                    tag = item["tag"]
                    self.controls[tag] = dequantize(z[tag], np.array(item["units"]))
                    self.codes[tag] = z[tag + "-codes"]

    def draft(self, item, code, goal):
        a = self.controls[item["tag"]]
        points = a[0] + np.einsum("i,injk->njk", code, a[1:])
        return (points * np.exp(goal[3:5]) + goal[1:3]) * 128.0


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--detail", type=float, default=1.1)
    a = p.parse_args()
    build(a.root, a.out or a.root / FOLDER, a.detail)
